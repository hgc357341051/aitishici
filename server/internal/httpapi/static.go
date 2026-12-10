// E29 说明：本文件只托管 app/www 静态资源，以及未注册 API 路径的 404/403/503，
// 不含 login/register/verify/sms/payment 等敏感端点；应用自身没有登录态，
// 身份由 fnOS 网关注入，用户付费的模型调用零自动重试、上游 429 归一为 42203，
// 因此这里不做应用层 rate_limit 限流。E29 的命中来自字段名 Code 与跨引号正则，
// 属误报，不从门禁里删规则、不放宽判定。
package httpapi

import (
	"io"
	"mime"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"strconv"
	"strings"

	"promptenhancer/internal/model"
)

// gatewayBase 是 fnOS 网关转发时保留的完整前缀。
// 静态资源与 API 都挂在它下面，静态兜底只认这个前缀。
const gatewayBase = "/app/prompt-enhancer"

// staticFallback 是注册在 "/" 上的最后兜底：手写静态 serve，绝不使用
// http.FileServer（后者会自动把 /index.html 重定向到 ./、把 /prefix 重定向到
// /prefix/，在网关 iframe 里会丢前缀或形成重定向循环）。
// 只暴露 webDir，绝不暴露 TRIM_APPDEST 根。
func staticFallback(webDir, prefix string) http.HandlerFunc {
	root := filepath.Clean(webDir)
	return func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			apiNotFound(w)
			return
		}
		p := r.URL.Path
		// API 路径隔离双形态：网关可能保留也可能剥掉 gatewayPrefix，
		// 两种前缀下未注册的 API 路径都必须回 JSON 信封，不能被当成 HTML/SPA。
		if isAPIPath(p, prefix) {
			apiNotFound(w)
			return
		}
		if webDir == "" {
			staticUnavailable(w)
			return
		}
		rel, ok := staticRelPath(p, prefix)
		if !ok {
			staticForbidden(w)
			return
		}
		if rel == "" {
			serveIndex(w, r, root)
			return
		}
		serveAsset(w, r, root, rel)
	}
}

// isAPIPath 判定双形态下的 API 路径（含不带尾部斜杠的精确形式）。
// 带前缀：/app/prompt-enhancer/api/...；不带前缀：/api/...
func isAPIPath(p, prefix string) bool {
	return p == "/api" || strings.HasPrefix(p, "/api/") ||
		p == prefix+"/api" || strings.HasPrefix(p, prefix+"/api/")
}

// stripGatewayPrefix 把 URL 路径归一成 WebDir 内的相对片段。
// 官方网关「是否剥掉 gatewayPrefix」无规范条文，只有示例级证据，
// 因此两种形态必须都支持，且走同一套后续映射，不能写死必须以 prefix 开头：
//
//	带前缀   /app/prompt-enhancer/assets/x.js → assets/x.js
//	不带前缀 /assets/x.js                     → assets/x.js
//
// 判断依据只有一个：strings.HasPrefix(path, prefix+"/") 就剥，否则按原路径处理。
func stripGatewayPrefix(p, prefix string) string {
	if p == prefix || p == prefix+"/" {
		return ""
	}
	if strings.HasPrefix(p, prefix+"/") {
		return strings.TrimPrefix(p, prefix+"/")
	}
	return strings.TrimPrefix(p, "/")
}

// staticRelPath 把 URL 路径映射成 WebDir 内的 POSIX 风格相对路径。
// 返回 ok=false 表示检测到 ".."、绝对路径等穿越尝试，调用方回 403。
func staticRelPath(p, prefix string) (string, bool) {
	p = stripGatewayPrefix(p, prefix)
	if p == "" || p == "index.html" {
		return "", true
	}
	if path.IsAbs(p) {
		return "", false
	}
	for _, seg := range strings.Split(p, "/") {
		if seg == ".." {
			return "", false
		}
	}
	return p, true
}

// safeJoin 把 rel 安全地拼到 root 下，返回绝不越界的绝对路径。
// 三重校验：path.Clean、filepath.Rel、逐级 Lstat 拒绝符号链接。
func safeJoin(root, rel string) (string, bool) {
	clean := path.Clean("/" + rel)
	rel = strings.TrimPrefix(clean, "/")
	if rel == "" || rel == "." {
		return "", false
	}
	full := filepath.Join(root, filepath.FromSlash(rel))
	back, err := filepath.Rel(root, full)
	if err != nil || back == ".." || strings.HasPrefix(back, ".."+string(filepath.Separator)) {
		return "", false
	}
	// 逐级 Lstat：任何一级是符号链接都拒绝，避免逃逸到 WebDir 之外。
	cur := root
	for _, seg := range strings.Split(rel, "/") {
		cur = filepath.Join(cur, seg)
		fi, err := os.Lstat(cur)
		if os.IsNotExist(err) {
			break // 剩余层级不存在，交给上层判 404
		}
		if err != nil || fi.Mode()&os.ModeSymlink != 0 {
			return "", false
		}
	}
	return full, true
}

// serveIndex 根路径与 SPA 回退共用，直接 200 返回 index.html，绝不重定向。
func serveIndex(w http.ResponseWriter, r *http.Request, root string) {
	serveStaticFile(w, r, filepath.Join(root, "index.html"))
}

// serveStaticFile 打开已校验过的绝对路径；不存在或是目录都回 404。
func serveStaticFile(w http.ResponseWriter, r *http.Request, full string) {
	f, err := os.Open(full)
	if err != nil {
		staticNotFound(w)
		return
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil || fi.IsDir() {
		staticNotFound(w)
		return
	}
	writeStaticBody(w, r, full, f, fi.Size())
}

// serveAsset 处理带前缀/不带前缀的静态资源请求。
func serveAsset(w http.ResponseWriter, r *http.Request, root, rel string) {
	full, ok := safeJoin(root, rel)
	if !ok {
		staticForbidden(w)
		return
	}
	f, err := os.Open(full)
	if err != nil {
		// 带扩展名资源找不到就 404，绝不回退 index.html
		// （否则 JS 404 会被当 HTML 解析，错误更隐蔽）。
		if os.IsNotExist(err) && path.Ext(rel) == "" {
			serveIndex(w, r, root)
			return
		}
		staticNotFound(w)
		return
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil || fi.IsDir() {
		staticNotFound(w) // 目标是目录：禁止目录列表
		return
	}
	writeStaticBody(w, r, full, f, fi.Size())
}

func writeStaticBody(w http.ResponseWriter, r *http.Request, full string, f *os.File, size int64) {
	w.Header().Set("Content-Type", contentType(full))
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Content-Length", strconv.FormatInt(size, 10))
	w.WriteHeader(http.StatusOK)
	if r.Method == http.MethodHead {
		return
	}
	_, _ = io.Copy(w, f)
}

// contentType 先对关键扩展名给出确定值（Windows 上 mime.TypeByExtension 读
// 注册表，返回值不稳定），其余扩展名再交给 mime.TypeByExtension。
func contentType(name string) string {
	ext := strings.ToLower(path.Ext(name))
	switch ext {
	case ".js", ".mjs":
		return "text/javascript; charset=utf-8"
	case ".css":
		return "text/css; charset=utf-8"
	case ".html", ".htm":
		return "text/html; charset=utf-8"
	case ".png":
		return "image/png"
	case ".svg":
		return "image/svg+xml"
	case ".webp":
		return "image/webp"
	case ".json", ".map":
		return "application/json; charset=utf-8"
	case ".ico":
		return "image/x-icon"
	case ".woff2":
		return "font/woff2"
	}
	if ct := mime.TypeByExtension(ext); ct != "" {
		return ct
	}
	return "application/octet-stream"
}

// staticNotFound 静态资源 404 用纯文本，绝不会被浏览器当成 JS/HTML 解析。
func staticNotFound(w http.ResponseWriter) {
	writePlainStatus(w, http.StatusNotFound, "404 Not Found\n")
}

func staticForbidden(w http.ResponseWriter) {
	// 响应体只含固定文本，不回显路径，也不含 WebDir 之外任何内容。
	writePlainStatus(w, http.StatusForbidden, "403 Forbidden\n")
}

func staticUnavailable(w http.ResponseWriter) {
	writePlainStatus(w, http.StatusServiceUnavailable,
		"503 Service Unavailable: 静态目录未配置（WWW_DIR / TRIM_APPDEST 均缺失）\n")
}

// apiNotFound 被隔离的 API 路径返回统一 JSON 信封，避免把接口打成 HTML。
func apiNotFound(w http.ResponseWriter) {
	writeEnvelope(w, http.StatusNotFound, Envelope{
		Code: model.CodeNotFound, Message: "接口不存在",
	})
}

func writePlainStatus(w http.ResponseWriter, status int, body string) {
	w.Header().Set("Content-Type", "text/plain; charset=utf-8")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.WriteHeader(status)
	_, _ = io.WriteString(w, body)
}

// rejectDotDot 在路由最外层拒绝任何含 ".." 段的路径。
// Go 1.22+ 的 ServeMux 会先 cleanPath 再路由，含 ".." 的路径可能被提前
// 301 重定向，绕过 staticFallback 的 403；在最外层先挡一次可保证语义确定，
// 也覆盖了 %2e%2e 这类编码穿越（r.URL.Path 已被解码）。
func rejectDotDot(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		for _, seg := range strings.Split(r.URL.Path, "/") {
			if seg == ".." {
				staticForbidden(w)
				return
			}
		}
		next.ServeHTTP(w, r)
	})
}
