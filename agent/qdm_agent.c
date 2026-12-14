/*
 * QDM Agent - the small program that stays running in the background.
 *
 * It keeps the tray icon, answers the browser extension, watches the clipboard and
 * wakes QDM for scheduled queues. The big app (QDM.exe) only runs while there is
 * work, so the always-on memory cost is a few MB.
 *
 *   extension  -> 127.0.0.1:PORT      (this agent)
 *   agent      -> 127.0.0.1:PORT+1    (QDM.exe, started on demand)
 *   QDM        -> agent /agent/notify (tray balloons, token protected)
 *
 * QDM writes <data>\agent-state.txt (port, clipboard, file types, next wake time,
 * menu labels) and <data>\ping.json (what /ping answers while QDM is closed).
 * The agent writes <data>\agent.txt (pid, port, token).
 *
 * Build: zig cc -target x86_64-windows-gnu -O2 qdm_agent.c -lws2_32 -lshell32 -luser32
 *        -ladvapi32 -mwindows -o QDMAgent.exe
 */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <shellapi.h>
#include <shlobj.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define WM_TRAY (WM_APP + 1)
#define WM_NOTIFY_MSG (WM_APP + 2)
#define ID_OPEN 1001
#define ID_ADD 1002
#define ID_EXIT 1003
#define TIMER_TICK 1
#define MAX_BODY (8 * 1024 * 1024)
#ifndef QDM_VERSION
#define QDM_VERSION "0.0.0"
#endif

static HINSTANCE g_inst;
static HWND g_hwnd;
static NOTIFYICONDATAW g_nid;
static UINT g_taskbar_created;
static wchar_t g_dir[MAX_PATH];      /* folder of QDMAgent.exe (and QDM.exe) */
static wchar_t g_qdm[MAX_PATH];      /* full path of QDM.exe */
static wchar_t g_data[MAX_PATH];     /* data folder */
static char g_token[40];
static int g_port = 9614;
static int g_clipboard = 1;
static char g_exts[4096] = ",3gp,7z,aac,ace,aif,apk,apks,appx,arj,asf,avi,bin,bz2,cab,deb,dmg,doc,docx,epub,exe,flac,gz,gzip,img,iso,jar,lzh,m4a,m4v,mkv,mov,mp3,mp4,mpa,mpe,mpeg,mpg,msi,msix,msu,ogg,ogv,opus,pdf,pps,ppt,pptx,qt,ra,rar,rm,rmvb,rpm,sea,sit,sitx,tar,tif,tiff,torrent,wav,webm,wma,wmv,xapk,xls,xlsx,xz,z,zip,zst,"; /* replaced by QDM's list */
static long long g_next_wake = 0, g_woken_for = 0;
static wchar_t g_menu_open[128] = L"Open QDM";
static wchar_t g_menu_add[128] = L"Add URL\x2026";
static wchar_t g_menu_exit[128] = L"Exit";
static FILETIME g_state_mtime;
static volatile LONG g_launching_until = 0; /* GetTickCount() deadline while QDM is starting */
static CRITICAL_SECTION g_lock;

/* ------------------------------------------------------------------ helpers */
static void path_join(wchar_t *out, const wchar_t *a, const wchar_t *b) {
    _snwprintf(out, MAX_PATH, L"%ls\\%ls", a, b);
    out[MAX_PATH - 1] = 0;
}

static void utf8_to_w(const char *s, wchar_t *out, int cap) {
    if (!MultiByteToWideChar(CP_UTF8, 0, s, -1, out, cap)) out[0] = 0;
    out[cap - 1] = 0;
}

static int read_file(const wchar_t *path, char **buf, DWORD *len) {
    HANDLE h = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                           OPEN_EXISTING, 0, NULL);
    if (h == INVALID_HANDLE_VALUE) return 0;
    DWORD size = GetFileSize(h, NULL);
    if (size == INVALID_FILE_SIZE || size > 1024 * 1024) { CloseHandle(h); return 0; }
    char *b = (char *)malloc(size + 1);
    DWORD got = 0;
    if (!b || !ReadFile(h, b, size, &got, NULL)) { free(b); CloseHandle(h); return 0; }
    CloseHandle(h);
    b[got] = 0;
    *buf = b;
    *len = got;
    return 1;
}

/* Is QDM's internal API (PORT+1) answering? */
static int qdm_running(void) {
    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET) return 0;
    struct sockaddr_in a = {0};
    a.sin_family = AF_INET;
    a.sin_port = htons((u_short)(g_port + 1));
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    /* non-blocking connect with a short timeout */
    u_long nb = 1;
    ioctlsocket(s, FIONBIO, &nb);
    connect(s, (struct sockaddr *)&a, sizeof a);
    fd_set w, e;
    FD_ZERO(&w); FD_ZERO(&e);
    FD_SET(s, &w); FD_SET(s, &e);
    struct timeval tv = {0, 300000};
    int ok = select(0, NULL, &w, &e, &tv) > 0 && FD_ISSET(s, &w) && !FD_ISSET(s, &e);
    closesocket(s);
    return ok;
}

static void launch_qdm(const wchar_t *args) {
    wchar_t cmd[MAX_PATH * 2];
    _snwprintf(cmd, MAX_PATH * 2, L"\"%ls\" %ls", g_qdm, args ? args : L"");
    cmd[MAX_PATH * 2 - 1] = 0;
    STARTUPINFOW si = {sizeof si};
    PROCESS_INFORMATION pi;
    if (CreateProcessW(g_qdm, cmd, NULL, NULL, FALSE, 0, NULL, g_dir, &si, &pi)) {
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
    }
}

/* Start QDM in the tray if needed and wait until it answers (max ~30 s). */
static int ensure_qdm(void) {
    if (qdm_running()) return 1;
    EnterCriticalSection(&g_lock);
    DWORD now = GetTickCount();
    if ((LONG)(g_launching_until - (LONG)now) <= 0) {
        g_launching_until = (LONG)(now + 30000);
        launch_qdm(L"--minimized --from-agent");
    }
    LeaveCriticalSection(&g_lock);
    for (int i = 0; i < 150; i++) {
        Sleep(200);
        if (qdm_running()) return 1;
    }
    return 0;
}

/* Send a command ("show", "addurl", "quit") to a running QDM. */
static int qdm_command(const char *cmd) {
    char body[128];
    int n = _snprintf(body, sizeof body, "{\"cmd\":\"%s\"}", cmd);
    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET) return 0;
    struct sockaddr_in a = {0};
    a.sin_family = AF_INET;
    a.sin_port = htons((u_short)(g_port + 1));
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    DWORD to = 3000;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char *)&to, sizeof to);
    if (connect(s, (struct sockaddr *)&a, sizeof a) != 0) { closesocket(s); return 0; }
    char head[512];
    int h = _snprintf(head, sizeof head,
                      "POST /control HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                      "X-QDM-Token: %s\r\nContent-Length: %d\r\nConnection: close\r\n\r\n", g_token, n);
    send(s, head, h, 0);
    send(s, body, n, 0);
    char buf[256];
    while (recv(s, buf, sizeof buf, 0) > 0) {}
    closesocket(s);
    return 1;
}

/* ------------------------------------------------------- state from QDM */
static void parse_state(void) {
    wchar_t path[MAX_PATH];
    path_join(path, g_data, L"agent-state.txt");
    WIN32_FILE_ATTRIBUTE_DATA fa;
    if (!GetFileAttributesExW(path, GetFileExInfoStandard, &fa)) return;
    if (CompareFileTime(&fa.ftLastWriteTime, &g_state_mtime) == 0) return;
    char *buf; DWORD len;
    if (!read_file(path, &buf, &len)) return;
    g_state_mtime = fa.ftLastWriteTime;
    char *line = strtok(buf, "\r\n");
    while (line) {
        char *eq = strchr(line, '=');
        if (eq) {
            *eq = 0;
            const char *k = line, *v = eq + 1;
            if (!strcmp(k, "port")) { int p = atoi(v); if (p > 1023 && p < 65535) g_port = p; }
            else if (!strcmp(k, "clipboard")) g_clipboard = atoi(v);
            else if (!strcmp(k, "exts")) { _snprintf(g_exts, sizeof g_exts, ",%s,", v); g_exts[sizeof g_exts - 1] = 0; }
            else if (!strcmp(k, "next_wake")) g_next_wake = _atoi64(v);
            else if (!strcmp(k, "menu_open")) utf8_to_w(v, g_menu_open, 128);
            else if (!strcmp(k, "menu_add")) utf8_to_w(v, g_menu_add, 128);
            else if (!strcmp(k, "menu_exit")) utf8_to_w(v, g_menu_exit, 128);
        }
        line = strtok(NULL, "\r\n");
    }
    free(buf);
}

static void write_agent_file(void) {
    wchar_t path[MAX_PATH], tmp[MAX_PATH];
    path_join(path, g_data, L"agent.txt");
    path_join(tmp, g_data, L"agent.txt.tmp");
    char txt[160];
    int n = _snprintf(txt, sizeof txt, "pid=%lu\nport=%d\ntoken=%s\n", GetCurrentProcessId(), g_port, g_token);
    HANDLE h = CreateFileW(tmp, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return;
    DWORD w;
    WriteFile(h, txt, n, &w, NULL);
    CloseHandle(h);
    MoveFileExW(tmp, path, MOVEFILE_REPLACE_EXISTING);
}

/* ------------------------------------------------------------- HTTP side */
typedef struct {
    char method[8];
    char path[512];
    char origin[256];
    char ctype[128];
    char token[64];
    int clen;
    char *body;
} Req;

static int send_all(SOCKET s, const char *p, int n) {
    while (n > 0) {
        int k = send(s, p, n, 0);
        if (k <= 0) return 0;
        p += k; n -= k;
    }
    return 1;
}

static int ext_origin(const char *o) {
    return !strncmp(o, "chrome-extension://", 19) || !strncmp(o, "moz-extension://", 16) ||
           !strncmp(o, "extension://", 12) || !strncmp(o, "safari-web-extension://", 23);
}

static void reply(SOCKET c, int code, const char *status, const char *origin, const char *ctype,
                  const char *body, int blen) {
    char head[768];
    int n = _snprintf(head, sizeof head,
                      "HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nConnection: close\r\n%s%s%s\r\n",
                      code, status, ctype, blen,
                      (origin[0] && ext_origin(origin)) ? "Access-Control-Allow-Origin: " : "",
                      (origin[0] && ext_origin(origin)) ? origin : "",
                      (origin[0] && ext_origin(origin)) ? "\r\n" : "");
    send_all(c, head, n);
    if (blen) send_all(c, body, blen);
}

static void reply_json(SOCKET c, int code, const char *status, const char *origin, const char *json) {
    reply(c, code, status, origin, "application/json", json, (int)strlen(json));
}

/* read headers + body; returns 0 on error */
static int read_request(SOCKET c, Req *r) {
    static const int CAP = 16384;
    char *buf = (char *)malloc(CAP + 1);
    if (!buf) return 0;
    int got = 0;
    char *end = NULL;
    while (got < CAP) {
        int k = recv(c, buf + got, CAP - got, 0);
        if (k <= 0) { free(buf); return 0; }
        got += k;
        buf[got] = 0;
        if ((end = strstr(buf, "\r\n\r\n")) != NULL) break;
    }
    if (!end) { free(buf); return 0; }
    *end = 0;
    char *body_start = end + 4;
    int have = got - (int)(body_start - buf);
    memset(r, 0, sizeof *r);
    sscanf(buf, "%7s %511s", r->method, r->path);
    char *line = strstr(buf, "\r\n");
    while (line) {
        line += 2;
        char *next = strstr(line, "\r\n");
        if (next) *next = 0;
        char *colon = strchr(line, ':');
        if (colon) {
            *colon = 0;
            char *v = colon + 1;
            while (*v == ' ') v++;
            if (!_stricmp(line, "Origin")) _snprintf(r->origin, sizeof r->origin - 1, "%s", v);
            else if (!_stricmp(line, "Content-Type")) _snprintf(r->ctype, sizeof r->ctype - 1, "%s", v);
            else if (!_stricmp(line, "Content-Length")) r->clen = atoi(v);
            else if (!_stricmp(line, "X-QDM-Token")) _snprintf(r->token, sizeof r->token - 1, "%s", v);
        }
        line = next;
    }
    if (r->clen < 0 || r->clen > MAX_BODY) { free(buf); return 0; }
    r->body = (char *)malloc(r->clen + 1);
    if (!r->body) { free(buf); return 0; }
    int copy = have < r->clen ? have : r->clen;
    memcpy(r->body, body_start, copy);
    while (copy < r->clen) {
        int k = recv(c, r->body + copy, r->clen - copy, 0);
        if (k <= 0) { free(buf); free(r->body); r->body = NULL; return 0; }
        copy += k;
    }
    r->body[r->clen] = 0;
    free(buf);
    return 1;
}

/* forward the request to QDM (PORT+1) and pass the answer back */
static void proxy(SOCKET c, Req *r) {
    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    struct sockaddr_in a = {0};
    a.sin_family = AF_INET;
    a.sin_port = htons((u_short)(g_port + 1));
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    DWORD to = 15000;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char *)&to, sizeof to);
    if (s == INVALID_SOCKET || connect(s, (struct sockaddr *)&a, sizeof a) != 0) {
        if (s != INVALID_SOCKET) closesocket(s);
        reply_json(c, 503, "Service Unavailable", r->origin, "{\"ok\":false,\"error\":\"app not running\"}");
        return;
    }
    char head[1400];
    int n = _snprintf(head, sizeof head,
                      "%s %s HTTP/1.1\r\nHost: 127.0.0.1\r\n%s%s%s%s%s%sContent-Length: %d\r\nConnection: close\r\n\r\n",
                      r->method, r->path,
                      r->origin[0] ? "Origin: " : "", r->origin, r->origin[0] ? "\r\n" : "",
                      r->ctype[0] ? "Content-Type: " : "", r->ctype, r->ctype[0] ? "\r\n" : "", r->clen);
    send_all(s, head, n);
    if (r->clen) send_all(s, r->body, r->clen);
    char buf[8192];
    int k;
    while ((k = recv(s, buf, sizeof buf, 0)) > 0) send_all(c, buf, k);
    closesocket(s);
}

static void serve_ping_file(SOCKET c, Req *r) {
    wchar_t path[MAX_PATH];
    path_join(path, g_data, L"ping.json");
    char *buf; DWORD len;
    if (read_file(path, &buf, &len)) {
        /* after an update QDM may not have run yet: report the installed version */
        char *v = strstr(buf, "\"version\": \"");
        char *ve = v ? strchr(v + 12, '"') : NULL;
        if (v && ve) {
            size_t out_cap = len + 64;
            char *out = (char *)malloc(out_cap);
            if (out) {
                int n = _snprintf(out, out_cap, "%.*s\"version\": \"%s%s", (int)(v - buf), buf, QDM_VERSION, ve);
                reply(c, 200, "OK", r->origin, "application/json", out, n);
                free(out);
                free(buf);
                return;
            }
        }
        reply(c, 200, "OK", r->origin, "application/json", buf, (int)len);
        free(buf);
    } else {
        /* QDM has not run yet (fresh install): the default file types */
        reply_json(c, 200, "OK", r->origin, "{\"ok\":true,\"app\":\"QDM\",\"agent\":true,\"version\":\"" QDM_VERSION
                   "\",\"capture\":true,\"excluded\":[],\"exts\":[\"3gp\", \"7z\", \"aac\", \"ace\", \"aif\", \"apk\", \"apks\", \"appx\", \"arj\", \"asf\", \"avi\", \"bin\", \"bz2\", \"cab\", \"deb\", \"dmg\", \"doc\", \"docx\", \"epub\", \"exe\", \"flac\", \"gz\", \"gzip\", \"img\", \"iso\", \"jar\", \"lzh\", \"m4a\", \"m4v\", \"mkv\", \"mov\", \"mp3\", \"mp4\", \"mpa\", \"mpe\", \"mpeg\", \"mpg\", \"msi\", \"msix\", \"msu\", \"ogg\", \"ogv\", \"opus\", \"pdf\", \"pps\", \"ppt\", \"pptx\", \"qt\", \"ra\", \"rar\", \"rm\", \"rmvb\", \"rpm\", \"sea\", \"sit\", \"sitx\", \"tar\", \"tif\", \"tiff\", \"torrent\", \"wav\", \"webm\", \"wma\", \"wmv\", \"xapk\", \"xls\", \"xlsx\", \"xz\", \"z\", \"zip\", \"zst\"]}");
    }
}

static DWORD WINAPI handle_client(LPVOID p) {
    SOCKET c = (SOCKET)(ULONG_PTR)p;
    DWORD to = 15000;
    setsockopt(c, SOL_SOCKET, SO_RCVTIMEO, (const char *)&to, sizeof to);
    Req r;
    if (!read_request(c, &r)) { closesocket(c); return 0; }
    char route[512];
    _snprintf(route, sizeof route - 1, "%s", r.path);
    route[sizeof route - 1] = 0;
    char *q = strchr(route, '?');
    if (q) *q = 0;
    size_t rl = strlen(route);
    if (rl > 1 && route[rl - 1] == '/') route[rl - 1] = 0;

    int is_agent_route = !strncmp(route, "/agent/", 7);
    if (is_agent_route) {
        /* only QDM itself (no browser Origin, right token) */
        if (r.origin[0] || strcmp(r.token, g_token) != 0) {
            reply_json(c, 403, "Forbidden", "", "{\"error\":\"forbidden\"}");
        } else if (!strcmp(route, "/agent/status")) {
            reply_json(c, 200, "OK", "", "{\"ok\":true,\"agent\":true}");
        } else if (!strcmp(route, "/agent/notify") && !strcmp(r.method, "POST")) {
            /* body: title \n text (UTF-8) */
            char *body = _strdup(r.body ? r.body : "");
            if (body) PostMessageW(g_hwnd, WM_NOTIFY_MSG, 0, (LPARAM)body);
            reply_json(c, 200, "OK", "", "{\"ok\":true}");
        } else if (!strcmp(route, "/agent/exit")) {
            reply_json(c, 200, "OK", "", "{\"ok\":true}");
            PostMessageW(g_hwnd, WM_CLOSE, 0, 0);
        } else if (!strcmp(route, "/agent/reload")) {
            g_state_mtime.dwLowDateTime = g_state_mtime.dwHighDateTime = 0;
            reply_json(c, 200, "OK", "", "{\"ok\":true}");
        } else {
            reply_json(c, 404, "Not Found", "", "{\"error\":\"not found\"}");
        }
    } else if (r.origin[0] && !ext_origin(r.origin)) {
        reply_json(c, 403, "Forbidden", "", "{\"error\":\"forbidden\"}"); /* web pages are not allowed */
    } else if (!strcmp(r.method, "OPTIONS")) {
        if (!ext_origin(r.origin)) {
            reply_json(c, 403, "Forbidden", "", "{\"error\":\"forbidden\"}");
        } else {
            char head[512];
            int n = _snprintf(head, sizeof head,
                              "HTTP/1.1 204 No Content\r\nAccess-Control-Allow-Origin: %s\r\n"
                              "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
                              "Access-Control-Allow-Headers: Content-Type\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
                              r.origin);
            send_all(c, head, n);
        }
    } else if (!strcmp(route, "/ping")) {
        if (qdm_running()) proxy(c, &r);
        else serve_ping_file(c, &r);
    } else if (!strcmp(r.method, "POST") && (!strcmp(route, "/download") || !strcmp(route, "/batch"))) {
        if (ensure_qdm()) proxy(c, &r);
        else reply_json(c, 503, "Service Unavailable", r.origin, "{\"ok\":false,\"error\":\"QDM did not start\"}");
    } else {
        reply_json(c, 404, "Not Found", r.origin, "{\"error\":\"not found\"}");
    }
    free(r.body);
    shutdown(c, SD_SEND);
    closesocket(c);
    return 0;
}

static DWORD WINAPI server_thread(LPVOID unused) {
    (void)unused;
    for (;;) {
        SOCKET ls = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        struct sockaddr_in a = {0};
        a.sin_family = AF_INET;
        a.sin_port = htons((u_short)g_port);
        a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        BOOL excl = TRUE;
        setsockopt(ls, SOL_SOCKET, SO_EXCLUSIVEADDRUSE, (const char *)&excl, sizeof excl);
        if (bind(ls, (struct sockaddr *)&a, sizeof a) == 0 && listen(ls, 16) == 0) {
            for (;;) {
                SOCKET c = accept(ls, NULL, NULL);
                if (c == INVALID_SOCKET) break;
                HANDLE t = CreateThread(NULL, 64 * 1024, handle_client, (LPVOID)(ULONG_PTR)c,
                                        STACK_SIZE_PARAM_IS_A_RESERVATION, NULL);
                if (t) CloseHandle(t); else closesocket(c);
            }
        }
        closesocket(ls);
        Sleep(3000); /* port busy (e.g. an older QDM still has it): try again */
    }
    return 0;
}

/* ------------------------------------------------------------ clipboard */
static DWORD WINAPI clip_forward(LPVOID p) {
    char *url = (char *)p;
    if (ensure_qdm()) {
        /* JSON-escape the URL (quotes and backslashes only; it is a single-line URL) */
        size_t n = strlen(url);
        char *body = (char *)malloc(n * 2 + 64);
        if (body) {
            char *o = body;
            o += sprintf(o, "{\"url\":\"");
            for (size_t i = 0; i < n; i++) {
                if (url[i] == '"' || url[i] == '\\') *o++ = '\\';
                if ((unsigned char)url[i] >= 0x20) *o++ = url[i];
            }
            o += sprintf(o, "\",\"source\":\"clipboard\"}");
            Req r = {0};
            strcpy(r.method, "POST");
            strcpy(r.path, "/download");
            strcpy(r.ctype, "application/json");
            r.body = body;
            r.clen = (int)(o - body);
            /* send it to QDM; the answer is not needed */
            SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
            struct sockaddr_in a = {0};
            a.sin_family = AF_INET;
            a.sin_port = htons((u_short)(g_port + 1));
            a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
            if (connect(s, (struct sockaddr *)&a, sizeof a) == 0) {
                char head[400];
                int h = _snprintf(head, sizeof head,
                                  "POST /download HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                                  "Content-Length: %d\r\nConnection: close\r\n\r\n", r.clen);
                send_all(s, head, h);
                send_all(s, body, r.clen);
                char buf[256];
                DWORD to = 5000;
                setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char *)&to, sizeof to);
                while (recv(s, buf, sizeof buf, 0) > 0) {}
            }
            closesocket(s);
            free(body);
        }
    }
    free(url);
    return 0;
}

static void on_clipboard(void) {
    if (!g_clipboard || qdm_running()) return; /* a running QDM watches the clipboard itself */
    if (!OpenClipboard(g_hwnd)) return;
    HANDLE h = GetClipboardData(CF_UNICODETEXT);
    char url[2048] = {0};
    if (h) {
        const wchar_t *w = (const wchar_t *)GlobalLock(h);
        if (w) {
            while (*w == L' ' || *w == L'\t') w++;
            if (wcslen(w) < 2000) WideCharToMultiByte(CP_UTF8, 0, w, -1, url, sizeof url, NULL, NULL);
            GlobalUnlock(h);
        }
    }
    CloseClipboard();
    size_t n = strlen(url);
    while (n && (url[n - 1] == ' ' || url[n - 1] == '\r' || url[n - 1] == '\n')) url[--n] = 0;
    if (!n || strchr(url, '\n') || strchr(url, ' ')) return;
    if (_strnicmp(url, "http://", 7) && _strnicmp(url, "https://", 8) && _strnicmp(url, "ftp://", 6)) return;
    /* file extension of the path */
    char path[2048];
    strcpy(path, url);
    char *cut = strpbrk(path, "?#");
    if (cut) *cut = 0;
    char *slash = strrchr(path, '/');
    char *dot = slash ? strrchr(slash, '.') : NULL;
    if (!dot || strlen(dot) < 2 || strlen(dot) > 9) return;
    char ext[16];
    _snprintf(ext, sizeof ext, ",%s,", dot + 1);
    ext[sizeof ext - 1] = 0;
    _strlwr(ext);
    if (!strstr(g_exts, ext)) return;
    char *copy = _strdup(url);
    HANDLE t = copy ? CreateThread(NULL, 64 * 1024, clip_forward, copy, STACK_SIZE_PARAM_IS_A_RESERVATION, NULL) : NULL;
    if (t) CloseHandle(t); else free(copy);
}

/* ------------------------------------------------------------- tray */
static void tray_add(void) {
    memset(&g_nid, 0, sizeof g_nid);
    g_nid.cbSize = sizeof g_nid;
    g_nid.hWnd = g_hwnd;
    g_nid.uID = 1;
    g_nid.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP;
    g_nid.uCallbackMessage = WM_TRAY;
    HICON small = (HICON)LoadImageW(g_inst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXSMICON),
                                    GetSystemMetrics(SM_CYSMICON), LR_DEFAULTCOLOR);
    if (!small) ExtractIconExW(g_qdm, 0, NULL, &small, 1);
    if (!small) small = LoadIcon(NULL, IDI_APPLICATION);
    g_nid.hIcon = small;
    wcscpy(g_nid.szTip, L"QDM \x2013 Quick Download Manager");
    Shell_NotifyIconW(NIM_ADD, &g_nid);
    g_nid.uVersion = NOTIFYICON_VERSION;
    Shell_NotifyIconW(NIM_SETVERSION, &g_nid);
}

static void tray_balloon(const char *utf8) {
    wchar_t all[600];
    utf8_to_w(utf8, all, 600);
    wchar_t *nl = wcschr(all, L'\n');
    const wchar_t *text = L"";
    if (nl) { *nl = 0; text = nl + 1; }
    g_nid.uFlags = NIF_INFO;
    _snwprintf(g_nid.szInfoTitle, 63, L"%ls", all);
    g_nid.szInfoTitle[63] = 0;
    _snwprintf(g_nid.szInfo, 255, L"%ls", text[0] ? text : L" ");
    g_nid.szInfo[255] = 0;
    g_nid.dwInfoFlags = NIIF_USER | NIIF_LARGE_ICON;
    Shell_NotifyIconW(NIM_MODIFY, &g_nid);
    g_nid.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP;
}

static void open_qdm(void) {
    if (qdm_running() && qdm_command("show")) return;
    launch_qdm(L"");
}

static void add_url(void) {
    if (qdm_running() && qdm_command("addurl")) return;
    launch_qdm(L"--add-url");
}

static void show_menu(void) {
    parse_state();
    POINT pt;
    GetCursorPos(&pt);
    HMENU m = CreatePopupMenu();
    AppendMenuW(m, MF_STRING, ID_OPEN, g_menu_open);
    AppendMenuW(m, MF_STRING, ID_ADD, g_menu_add);
    AppendMenuW(m, MF_SEPARATOR, 0, NULL);
    AppendMenuW(m, MF_STRING, ID_EXIT, g_menu_exit);
    SetMenuDefaultItem(m, ID_OPEN, FALSE);
    SetForegroundWindow(g_hwnd);
    TrackPopupMenu(m, TPM_RIGHTBUTTON | TPM_BOTTOMALIGN, pt.x, pt.y, 0, g_hwnd, NULL);
    PostMessageW(g_hwnd, WM_NULL, 0, 0);
    DestroyMenu(m);
}

static void trim_memory(void) {
    SetProcessWorkingSetSize(GetCurrentProcess(), (SIZE_T)-1, (SIZE_T)-1);
}

static LRESULT CALLBACK wndproc(HWND h, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == g_taskbar_created && g_taskbar_created) { tray_add(); return 0; }
    switch (msg) {
    case WM_TRAY:
        switch (LOWORD(lp)) {
        case WM_LBUTTONDBLCLK: case NIN_BALLOONUSERCLICK: open_qdm(); break;
        case WM_RBUTTONUP: case WM_CONTEXTMENU: show_menu(); break;
        }
        return 0;
    case WM_COMMAND:
        switch (LOWORD(wp)) {
        case ID_OPEN: open_qdm(); break;
        case ID_ADD: add_url(); break;
        case ID_EXIT:
            if (qdm_running()) qdm_command("quit");
            DestroyWindow(h);
            break;
        }
        return 0;
    case WM_NOTIFY_MSG: {
        char *body = (char *)lp;
        tray_balloon(body);
        free(body);
        return 0;
    }
    case WM_CLIPBOARDUPDATE:
        on_clipboard();
        return 0;
    case WM_TIMER: {
        parse_state();
        long long now = (long long)time(NULL);
        /* wake QDM a little before a scheduled queue starts */
        if (g_next_wake > 0 && g_next_wake != g_woken_for && now >= g_next_wake - 50 && now < g_next_wake + 120) {
            g_woken_for = g_next_wake;
            if (!qdm_running()) launch_qdm(L"--minimized --from-agent --scheduled");
        }
        static int n = 0;
        if (++n % 20 == 0) trim_memory(); /* about every 5 minutes */
        return 0;
    }
    case WM_QUERYENDSESSION:
        return TRUE;
    case WM_ENDSESSION:
        if (wp) DestroyWindow(h);
        return 0;
    case WM_CLOSE:
        DestroyWindow(h);
        return 0;
    case WM_DESTROY:
        Shell_NotifyIconW(NIM_DELETE, &g_nid);
        RemoveClipboardFormatListener(h);
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(h, msg, wp, lp);
}

/* ------------------------------------------------------------ startup */
static void make_token(void) {
    unsigned char r[16];
    HCRYPTPROV p;
    if (CryptAcquireContextW(&p, NULL, NULL, PROV_RSA_FULL, CRYPT_VERIFYCONTEXT)) {
        CryptGenRandom(p, sizeof r, r);
        CryptReleaseContext(p, 0);
    } else {
        srand((unsigned)GetTickCount() ^ GetCurrentProcessId());
        for (int i = 0; i < 16; i++) r[i] = (unsigned char)rand();
    }
    for (int i = 0; i < 16; i++) sprintf(g_token + i * 2, "%02x", r[i]);
}

static void find_paths(void) {
    GetModuleFileNameW(NULL, g_dir, MAX_PATH);
    wchar_t *s = wcsrchr(g_dir, L'\\');
    if (s) *s = 0;
    path_join(g_qdm, g_dir, L"QDM.exe");
    wchar_t env[MAX_PATH];
    if (GetEnvironmentVariableW(L"FASTDM_DATA_DIR", env, MAX_PATH) && env[0]) {
        wcscpy(g_data, env);
    } else {
        wchar_t appdata[MAX_PATH];
        if (SHGetFolderPathW(NULL, CSIDL_APPDATA, NULL, 0, appdata) != S_OK) wcscpy(appdata, L".");
        path_join(g_data, appdata, L"QDM");
    }
    CreateDirectoryW(g_data, NULL);
}

int WINAPI WinMain(HINSTANCE inst, HINSTANCE prev, LPSTR cmdline, int show) {
    (void)prev; (void)cmdline; (void)show;
    g_inst = inst;
    HANDLE mutex = CreateMutexW(NULL, TRUE, L"Local\\QDMAgent");
    if (GetLastError() == ERROR_ALREADY_EXISTS) {
        /* already running: "--open" still opens the app window */
        if (wcsstr(GetCommandLineW(), L"--open")) {
            find_paths();
            parse_state();
            open_qdm();
        }
        return 0;
    }
    InitializeCriticalSection(&g_lock);
    find_paths();
    make_token();
    parse_state();
    WSADATA wsa;
    WSAStartup(MAKEWORD(2, 2), &wsa);
    write_agent_file();

    WNDCLASSW wc = {0};
    wc.lpfnWndProc = wndproc;
    wc.hInstance = inst;
    wc.lpszClassName = L"QDMAgentWindow";
    RegisterClassW(&wc);
    /* a normal hidden top-level window: it receives WM_ENDSESSION from the installer's restart manager */
    g_hwnd = CreateWindowExW(0, wc.lpszClassName, L"QDM Agent", WS_OVERLAPPED, 0, 0, 0, 0, NULL, NULL, inst, NULL);
    g_taskbar_created = RegisterWindowMessageW(L"TaskbarCreated");
    tray_add();
    AddClipboardFormatListener(g_hwnd);
    SetTimer(g_hwnd, TIMER_TICK, 15000, NULL);

    HANDLE t = CreateThread(NULL, 64 * 1024, server_thread, NULL, STACK_SIZE_PARAM_IS_A_RESERVATION, NULL);
    if (t) CloseHandle(t);

    if (wcsstr(GetCommandLineW(), L"--open")) open_qdm();
    trim_memory();

    MSG m;
    while (GetMessageW(&m, NULL, 0, 0) > 0) {
        TranslateMessage(&m);
        DispatchMessageW(&m);
    }
    wchar_t path[MAX_PATH];
    path_join(path, g_data, L"agent.txt");
    DeleteFileW(path);
    WSACleanup();
    if (mutex) CloseHandle(mutex);
    return 0;
}
