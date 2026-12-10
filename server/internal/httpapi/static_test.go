package httpapi

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const (
	staticIndexHTML = "<!doctype html><html><head></head><body>app-root</body></html>"
	staticJSBody    = "console.log('static-ok');"
	outsideSentinel = "OUTSIDE_WEBDIR_SENTINEL"
	staticPNGMagic  = "\x89PNG\r\n\x1a\n"
)

// newStaticWebDir 造一个最小 app/www，并在 WebDir 之外放一个哨兵文件，
// 用于验证穿越请求既回 403、响应体也不含 WebDir 之外的内容。
func newStaticWebDir(t *testing.T) (webDir, outsideFile string) {
	t.Helper()
	root := t.TempDir()
	webDir = filepath.Join(root, "www")
	if err := os.MkdirAll(filepath.Join(webDir, "assets"), 0700); err != nil {
		t.Fatal(err)
	}
	files := map[string]string{
		"index.html":      staticIndexHTML,
		"assets/app.js":   staticJSBody,
		"assets/site.css": "body{margin:0}",
		"reward-code.png": staticPNGMagic,
		"logo.svg":        "<svg></svg>",
		"banner.webp":     "RIFFWEBP",
	}
	for name, body := range files {
		if err := os.WriteFile(filepath.Join(webDir, filepath.FromSlash(name)), []byte(body), 0600); err != nil {
			t.Fatal(err)
		}
	}
	outsideFile = filepath.Join(root, "secret.txt")
	if err := os.WriteFile(outsideFile, []byte(outsideSentinel), 0600); err != nil {
		t.Fatal(err)
	}
	return webDir, outsideFile
}

func staticRequest(h http.Handler, method, target string) *httptest.ResponseRecorder {
	req := httptest.NewRequest(method, target, nil)
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func newStaticRouter(webDir string) http.Handler {
	return NewRouter(Deps{WebDir: webDir})
}

func TestStaticRootPathsReturnIndexWithoutRedirect(t *testing.T) {
	webDir, _ := newStaticWebDir(t)
	h := newStaticRouter(webDir)
	targets := []string{
		gatewayBase,
		gatewayBase + "/",
		gatewayBase + "/index.html",
		"/",
	}
	for _, target := range targets {
		t.Run(target, func(t *testing.T) {
			rec := staticRequest(h, http.MethodGet, target)
			if rec.Code != http.StatusOK {
				t.Fatalf("GET %s status = %d, want 200（绝不重定向）", target, rec.Code)
			}
			if loc := rec.Header().Get("Location"); loc != "" {
				t.Fatalf("GET %s 出现重定向 Location=%q", target, loc)
			}
			if ct := rec.Header().Get("Content-Type"); !strings.Contains(ct, "text/html") {
				t.Fatalf("GET %s Content-Type = %q, want text/html", target, ct)
			}
			if rec.Body.String() != staticIndexHTML {
				t.Fatalf("GET %s body = %q, want index.html", target, rec.Body.String())
			}
			if rec.Header().Get("X-Content-Type-Options") != "nosniff" {
				t.Fatal("缺少 X-Content-Type-Options: nosniff")
			}
		})
	}
}

func TestStaticAssetsServedWithContentType(t *testing.T) {
	webDir, _ := newStaticWebDir(t)
	h := newStaticRouter(webDir)
	cases := []struct {
		target string
		body   string
		ct     string
	}{
		{gatewayBase + "/assets/app.js", staticJSBody, "javascript"},
		{"/assets/app.js", staticJSBody, "javascript"},
		{gatewayBase + "/assets/site.css", "body{margin:0}", "text/css"},
		{gatewayBase + "/logo.svg", "<svg></svg>", "image/svg+xml"},
		{gatewayBase + "/banner.webp", "RIFFWEBP", "image/webp"},
	}
	for _, tc := range cases {
		t.Run(tc.target, func(t *testing.T) {
			rec := staticRequest(h, http.MethodGet, tc.target)
			if rec.Code != http.StatusOK {
				t.Fatalf("status = %d, want 200", rec.Code)
			}
			if !strings.Contains(rec.Header().Get("Content-Type"), tc.ct) {
				t.Fatalf("Content-Type = %q, want contains %q", rec.Header().Get("Content-Type"), tc.ct)
			}
			if rec.Header().Get("X-Content-Type-Options") != "nosniff" {
				t.Fatal("缺少 X-Content-Type-Options: nosniff")
			}
			if rec.Body.String() != tc.body {
				t.Fatalf("body = %q, want %q", rec.Body.String(), tc.body)
			}
		})
	}
}

func TestStaticRewardCodePNG(t *testing.T) {
	webDir, _ := newStaticWebDir(t)
	h := newStaticRouter(webDir)
	rec := staticRequest(h, http.MethodGet, gatewayBase+"/reward-code.png")
	if rec.Code != http.StatusOK {
		t.Fatalf("reward-code.png status = %d, want 200（装机赞赏码不能裂图）", rec.Code)
	}
	if ct := rec.Header().Get("Content-Type"); ct != "image/png" {
		t.Fatalf("reward-code.png Content-Type = %q, want image/png", ct)
	}
	if rec.Body.String() != staticPNGMagic {
		t.Fatalf("reward-code.png body = %q, want PNG magic", rec.Body.String())
	}
}

func TestStaticTraversalForbidden(t *testing.T) {
	webDir, _ := newStaticWebDir(t)
	h := newStaticRouter(webDir)
	targets := []string{
		gatewayBase + "/../secret.txt",
		gatewayBase + "/%2e%2e/secret.txt",
		gatewayBase + "/assets/../../secret.txt",
	}
	for _, target := range targets {
		t.Run(target, func(t *testing.T) {
			rec := staticRequest(h, http.MethodGet, target)
			if rec.Code != http.StatusForbidden {
				t.Fatalf("status = %d, want 403（穿越必须被拒）", rec.Code)
			}
			if strings.Contains(rec.Body.String(), outsideSentinel) {
				t.Fatalf("响应体泄漏 WebDir 之外内容: %q", rec.Body.String())
			}
			if strings.Contains(rec.Body.String(), "secret.txt") {
				t.Fatalf("响应体不应回显请求路径: %q", rec.Body.String())
			}
		})
	}
}

func TestStaticAPIHealthStillGoesToAPI(t *testing.T) {
	webDir, _ := newStaticWebDir(t)
	h := newStaticRouter(webDir)
	for _, target := range []string{
		"/api/v1/health",
		gatewayBase + "/api/v1/health",
	} {
		t.Run(target, func(t *testing.T) {
			rec := staticRequest(h, http.MethodGet, target)
			if rec.Code != http.StatusOK {
				t.Fatalf("status = %d, want 200", rec.Code)
			}
			var env struct {
				Code int `json:"code"`
			}
			if err := json.Unmarshal(rec.Body.Bytes(), &env); err != nil || env.Code != 0 {
				t.Fatalf("body = %q, err = %v，API 端点不能被静态兜底吃掉", rec.Body.String(), err)
			}
			if !strings.Contains(rec.Header().Get("Content-Type"), "application/json") {
				t.Fatal("health 必须返回 JSON 信封")
			}
		})
	}
	// 未注册的 API 路径也要回 JSON 404，不能被当成 HTML/SPA。
	rec := staticRequest(h, http.MethodGet, "/api/v1/not-exist")
	if rec.Code != http.StatusNotFound {
		t.Fatalf("未注册 API 路径 status = %d, want 404", rec.Code)
	}
	var env struct {
		Code int `json:"code"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &env); err != nil || env.Code != 40401 {
		t.Fatalf("未注册 API 路径应返回 40401 JSON 信封，body=%q err=%v", rec.Body.String(), err)
	}
}

func TestStaticMissingAssetAndSPAFallback(t *testing.T) {
	webDir, _ := newStaticWebDir(t)
	h := newStaticRouter(webDir)
	// 带扩展名资源不存在：404，绝不回退 index.html
	rec := staticRequest(h, http.MethodGet, gatewayBase+"/missing.js")
	if rec.Code != http.StatusNotFound {
		t.Fatalf("missing.js status = %d, want 404", rec.Code)
	}
	if strings.Contains(rec.Body.String(), staticIndexHTML) {
		t.Fatal("带扩展名资源 404 不得回退 index.html（JS 会被当 HTML 解析）")
	}
	// 无扩展名路径：SPA 回退到 index.html
	rec = staticRequest(h, http.MethodGet, gatewayBase+"/history/detail")
	if rec.Code != http.StatusOK || rec.Body.String() != staticIndexHTML {
		t.Fatalf("SPA 回退 status=%d body=%q, want 200 + index.html", rec.Code, rec.Body.String())
	}
}

func TestStaticDirectoryReturns404(t *testing.T) {
	webDir, _ := newStaticWebDir(t)
	h := newStaticRouter(webDir)
	rec := staticRequest(h, http.MethodGet, gatewayBase+"/assets")
	if rec.Code != http.StatusNotFound {
		t.Fatalf("目录请求 status = %d, want 404（禁止目录列表）", rec.Code)
	}
}

func TestStaticEmptyWebDirReturns503(t *testing.T) {
	h := newStaticRouter("")
	rec := staticRequest(h, http.MethodGet, gatewayBase+"/")
	if rec.Code != http.StatusServiceUnavailable {
		t.Fatalf("WebDir 为空 status = %d, want 503", rec.Code)
	}
	if strings.TrimSpace(rec.Body.String()) == "" {
		t.Fatal("503 必须有明确原因，不能是空响应")
	}
	if !strings.Contains(rec.Body.String(), "WWW_DIR") {
		t.Fatalf("503 应指名 WWW_DIR 缺失，body=%q", rec.Body.String())
	}
}

func TestStaticRelPathRejectsTraversal(t *testing.T) {
	cases := []struct {
		in   string
		ok   bool
		want string
	}{
		{gatewayBase, true, ""},
		{gatewayBase + "/", true, ""},
		{gatewayBase + "/index.html", true, ""},
		{gatewayBase + "/assets/app.js", true, "assets/app.js"},
		{gatewayBase + "/../secret.txt", false, ""},
		{gatewayBase + "/assets/../../x", false, ""},
		{"/api/v1/health", true, "api/v1/health"},
	}
	for _, tc := range cases {
		got, ok := staticRelPath(tc.in, gatewayBase)
		if ok != tc.ok || got != tc.want {
			t.Errorf("staticRelPath(%q) = (%q,%v), want (%q,%v)", tc.in, got, ok, tc.want, tc.ok)
		}
	}
}

func TestSafeJoinStaysInsideWebDir(t *testing.T) {
	webDir, _ := newStaticWebDir(t)
	// 即使 rel 里混有 ".."，path.Clean 也把它夹在根内，filepath.Rel 再复核一次。
	full, ok := safeJoin(webDir, "assets/../../secret.txt")
	if !ok {
		t.Fatal("safeJoin 应把路径夹回 WebDir 内")
	}
	back, err := filepath.Rel(webDir, full)
	if err != nil || back == ".." || strings.HasPrefix(back, ".."+string(filepath.Separator)) {
		t.Fatalf("safeJoin 越界: full=%q rel=%q err=%v", full, back, err)
	}
}

func TestSafeJoinRejectsSymlink(t *testing.T) {
	webDir, outsideFile := newStaticWebDir(t)
	link := filepath.Join(webDir, "escape")
	if err := os.Symlink(filepath.Dir(outsideFile), link); err != nil {
		t.Skipf("当前环境不允许创建符号链接，跳过: %v", err)
	}
	if _, ok := safeJoin(webDir, "escape/secret.txt"); ok {
		t.Fatal("符号链接指向 WebDir 之外时必须拒绝")
	}
}

func TestContentTypeFallback(t *testing.T) {
	if ct := contentType("x.bin"); ct != "application/octet-stream" {
		t.Fatalf("未知扩展名 Content-Type = %q, want application/octet-stream", ct)
	}
	if ct := contentType("x.js"); !strings.Contains(ct, "javascript") {
		t.Fatalf(".js Content-Type = %q", ct)
	}
}
