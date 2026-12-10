package httpapi

import (
	"encoding/json"
	"net/http"
	"strings"
	"testing"
)

// TestStaticBothPrefixForms 覆盖装机实测 A1：官方网关「是否剥掉 gatewayPrefix」
// 无规范条文，只有示例级证据。两种形态必须走同一套映射，结果完全一致。
func TestStaticBothPrefixForms(t *testing.T) {
	webDir, _ := newStaticWebDir(t)
	h := newStaticRouter(webDir)
	forms := []struct {
		name  string
		base  string   // 拼请求路径的根："" 表示网关剥了前缀
		roots []string // 根路径的几种写法
	}{
		{
			name:  "with_prefix",
			base:  gatewayBase,
			roots: []string{gatewayBase, gatewayBase + "/", gatewayBase + "/index.html"},
		},
		{
			name:  "without_prefix",
			base:  "",
			roots: []string{"/", "/index.html"},
		},
	}
	for _, f := range forms {
		t.Run(f.name, func(t *testing.T) {
			// 1) 根路径 200 + index.html，绝不重定向
			for _, target := range f.roots {
				rec := staticRequest(h, http.MethodGet, target)
				if rec.Code != http.StatusOK || rec.Body.String() != staticIndexHTML {
					t.Fatalf("GET %s status=%d body=%q, want 200 + index.html", target, rec.Code, rec.Body.String())
				}
				if loc := rec.Header().Get("Location"); loc != "" {
					t.Fatalf("GET %s 出现重定向 %q", target, loc)
				}
			}
			// 2) assets 与图片 200 + 正确 Content-Type
			rec := staticRequest(h, http.MethodGet, f.base+"/assets/app.js")
			if rec.Code != http.StatusOK ||
				!strings.Contains(rec.Header().Get("Content-Type"), "javascript") ||
				rec.Body.String() != staticJSBody {
				t.Fatalf("assets/app.js status=%d ct=%q body=%q",
					rec.Code, rec.Header().Get("Content-Type"), rec.Body.String())
			}
			rec = staticRequest(h, http.MethodGet, f.base+"/reward-code.png")
			if rec.Code != http.StatusOK || rec.Header().Get("Content-Type") != "image/png" {
				t.Fatalf("reward-code.png status=%d ct=%q, want 200 image/png",
					rec.Code, rec.Header().Get("Content-Type"))
			}
			// 3) 穿越 403，且响应体不含 WebDir 之外内容
			for _, target := range []string{
				f.base + "/../secret.txt",
				f.base + "/%2e%2e/secret.txt",
			} {
				rec := staticRequest(h, http.MethodGet, target)
				if rec.Code != http.StatusForbidden {
					t.Fatalf("GET %s status=%d, want 403", target, rec.Code)
				}
				if strings.Contains(rec.Body.String(), outsideSentinel) {
					t.Fatalf("GET %s 响应体泄漏 WebDir 之外内容: %q", target, rec.Body.String())
				}
			}
			// 4) API 不被吃掉：已注册端点仍 code:0，未注册端点回 404 JSON 信封
			rec = staticRequest(h, http.MethodGet, f.base+"/api/v1/health")
			if rec.Code != http.StatusOK {
				t.Fatalf("health status=%d, want 200", rec.Code)
			}
			var env struct {
				Code int `json:"code"`
			}
			if err := json.Unmarshal(rec.Body.Bytes(), &env); err != nil || env.Code != 0 {
				t.Fatalf("health body=%q err=%v，API 被静态兜底吃掉", rec.Body.String(), err)
			}
			rec = staticRequest(h, http.MethodGet, f.base+"/api/v1/not-exist")
			if rec.Code != http.StatusNotFound ||
				!strings.Contains(rec.Header().Get("Content-Type"), "application/json") {
				t.Fatalf("未注册 API status=%d ct=%q body=%q，应回 404 JSON 信封",
					rec.Code, rec.Header().Get("Content-Type"), rec.Body.String())
			}
		})
	}
}

// TestStripGatewayPrefixBothForms 锁定「有前缀就剥、没有就按原路径」这一个判断。
func TestStripGatewayPrefixBothForms(t *testing.T) {
	cases := []struct {
		in   string
		want string
	}{
		{gatewayBase, ""},
		{gatewayBase + "/", ""},
		{gatewayBase + "/index.html", "index.html"},
		{gatewayBase + "/assets/app.js", "assets/app.js"},
		{gatewayBase + "/reward-code.png", "reward-code.png"},
		{"/", ""},
		{"/index.html", "index.html"},
		{"/assets/app.js", "assets/app.js"},
		{"/reward-code.png", "reward-code.png"},
		{"/history/detail", "history/detail"},
	}
	for _, tc := range cases {
		if got := stripGatewayPrefix(tc.in, gatewayBase); got != tc.want {
			t.Errorf("stripGatewayPrefix(%q) = %q, want %q", tc.in, got, tc.want)
		}
	}
}

// TestIsAPIPathBothForms 双形态下 API 路径必须被隔离，静态路径不得误判。
func TestIsAPIPathBothForms(t *testing.T) {
	for _, p := range []string{
		"/api", "/api/", "/api/v1/health",
		gatewayBase + "/api", gatewayBase + "/api/", gatewayBase + "/api/v1/health",
	} {
		if !isAPIPath(p, gatewayBase) {
			t.Errorf("isAPIPath(%q) = false，API 路径漏隔离", p)
		}
	}
	for _, p := range []string{
		"/", "/index.html", "/assets/app.js", "/reward-code.png", "/history/detail",
		gatewayBase, gatewayBase + "/", gatewayBase + "/index.html",
		gatewayBase + "/assets/app.js", gatewayBase + "/reward-code.png",
	} {
		if isAPIPath(p, gatewayBase) {
			t.Errorf("isAPIPath(%q) = true，静态路径被误判为 API", p)
		}
	}
}

// TestStaticRelPathBothForms 相对路径与穿越判定在双形态下必须一致。
func TestStaticRelPathBothForms(t *testing.T) {
	for _, base := range []string{"", gatewayBase} {
		got, ok := staticRelPath(base+"/assets/app.js", gatewayBase)
		if !ok || got != "assets/app.js" {
			t.Errorf("base=%q staticRelPath(assets) = (%q,%v), want (assets/app.js,true)", base, got, ok)
		}
		got, ok = staticRelPath(base+"/", gatewayBase)
		if !ok || got != "" {
			t.Errorf("base=%q staticRelPath(root) = (%q,%v), want (\"\",true)", base, got, ok)
		}
		if _, ok := staticRelPath(base+"/../secret.txt", gatewayBase); ok {
			t.Errorf("base=%q 穿越路径未被拒绝", base)
		}
	}
}
