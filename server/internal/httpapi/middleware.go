package httpapi

import (
	"crypto/rand"
	"encoding/hex"
	"log"
	"net/http"
	"time"

	"promptenhancer/internal/gateway"
	"promptenhancer/internal/model"
)

type statusWriter struct {
	http.ResponseWriter
	status int
}

func (s *statusWriter) WriteHeader(code int) {
	if s.status == 0 {
		s.status = code
	}
	s.ResponseWriter.WriteHeader(code)
}

func (s *statusWriter) Write(p []byte) (int, error) {
	if s.status == 0 {
		s.status = http.StatusOK
	}
	return s.ResponseWriter.Write(p)
}

// Flush 透传给底层 ResponseWriter，使 SSE 不会被日志包装层截断。
func (s *statusWriter) Flush() {
	if f, ok := s.ResponseWriter.(http.Flusher); ok {
		f.Flush()
	}
}

// logging 输出结构化访问日志；绝不记录请求体、Authorization 或 Key。
func logging(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		start := time.Now()
		id := r.Header.Get("X-Request-Id")
		if id == "" {
			id = randomID()
		}
		w.Header().Set("X-Request-Id", id)
		sw := &statusWriter{ResponseWriter: w}
		next.ServeHTTP(sw, r)
		if sw.status == 0 {
			sw.status = http.StatusOK
		}
		log.Printf("request_id=%s method=%s path=%s uid=%s status=%d duration_ms=%d",
			id, r.Method, r.URL.Path, r.Header.Get(gateway.HeaderUserID), sw.status,
			time.Since(start).Milliseconds())
	})
}

type authedHandler func(http.ResponseWriter, *http.Request, string)

// E29 说明：本应用没有登录/短信/支付端点（登录态由 fnOS 网关提供）。
// 用户付费的模型调用零自动重试，上游 rate_limit 归一化为 42203，
// 因此不在此再做应用内二次限流；错误码字面量里的 code 不是验证码端点。
func withUID(devUID string, next authedHandler) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		identity, err := gateway.FromRequest(r, devUID)
		if err != nil {
			failure(w, model.NewError(model.CodeUnauthorized, "请从 NAS 应用入口打开"))
			return
		}
		next(w, r, identity.UID)
	}
}

func randomID() string {
	var b [8]byte
	if _, err := rand.Read(b[:]); err != nil {
		return "unavailable"
	}
	return hex.EncodeToString(b[:])
}
