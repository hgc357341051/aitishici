package provider

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"
)

const (
	connectTimeout  = 3 * time.Second
	firstByteBudget = 15 * time.Second
	maxResponseSize = 4 << 20
)

var errBodyTooLarge = errors.New("upstream response exceeds 4MB")

// ValidateBaseURL 允许内网地址（本地 Ollama 必需），但只放行 http/https。
func ValidateBaseURL(raw string) error {
	u, err := url.Parse(strings.TrimSpace(raw))
	if err != nil || u == nil {
		return errors.New("base_url 不是合法 URL")
	}
	if u.Scheme != "http" && u.Scheme != "https" {
		return errors.New("base_url 仅支持 http/https")
	}
	if u.Host == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" {
		return errors.New("base_url 不合法：禁止用户信息、查询参数或片段")
	}
	if strings.ContainsAny(raw, "\r\n\t") {
		return errors.New("base_url 含控制字符")
	}
	return nil
}

// endpoint 统一去尾部斜杠，避免生成 //chat/completions。
func endpoint(base, path string) string {
	return strings.TrimRight(base, "/") + path
}

// newClient 禁止跟随重定向；连接 3s、TLS 3s、首字节 15s。
func newClient() *http.Client {
	transport := &http.Transport{
		DialContext:           (&net.Dialer{Timeout: connectTimeout, KeepAlive: 30 * time.Second}).DialContext,
		TLSHandshakeTimeout:   connectTimeout,
		ResponseHeaderTimeout: firstByteBudget,
		MaxIdleConns:          10,
		IdleConnTimeout:       30 * time.Second,
	}
	return &http.Client{
		Transport: transport,
		CheckRedirect: func(*http.Request, []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}
}

func newRequest(ctx context.Context, method, target string, payload any, headers map[string]string) (*http.Request, error) {
	var body io.Reader
	if payload != nil {
		raw, err := json.Marshal(payload)
		if err != nil {
			return nil, err
		}
		body = bytes.NewReader(raw)
	}
	req, err := http.NewRequestWithContext(ctx, method, target, body)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	for name, value := range headers {
		req.Header.Set(name, value)
	}
	return req, nil
}

// statusError 只返回固定摘要，绝不读取上游错误正文。
func statusError(status int) *ProviderError {
	switch status {
	case 401, 403:
		return errAuth
	case 429:
		return errRateLimit
	case 408, 504:
		return errTimeout
	default:
		if status >= 500 {
			return errUpstream
		}
		return errInvalidResponse
	}
}

func doError(ctx context.Context, err error) *ProviderError {
	if errors.Is(ctx.Err(), context.DeadlineExceeded) || errors.Is(err, context.DeadlineExceeded) {
		return errTimeout
	}
	var urlErr *url.Error
	if errors.As(err, &urlErr) && urlErr.Timeout() {
		return errTimeout
	}
	return errUpstream
}

// limitedReader 在超过 4MB 时报错，供流式与非流式共用。
type limitedReader struct {
	reader    io.Reader
	remaining int64
}

func (l *limitedReader) Read(p []byte) (int, error) {
	if l.remaining <= 0 {
		return 0, errBodyTooLarge
	}
	if int64(len(p)) > l.remaining {
		p = p[:int(l.remaining)]
	}
	n, err := l.reader.Read(p)
	l.remaining -= int64(n)
	return n, err
}

func limitBody(body io.Reader) io.Reader {
	return &limitedReader{reader: body, remaining: maxResponseSize}
}

func readLimited(body io.Reader) ([]byte, error) {
	data, err := io.ReadAll(limitBody(body))
	if errors.Is(err, errBodyTooLarge) {
		return nil, errInvalidResponse
	}
	return data, err
}

func decodeJSON(data []byte, dst any) error {
	if err := json.Unmarshal(data, dst); err != nil {
		return fmt.Errorf("%w: %v", errInvalidResponse, "JSON 解析失败")
	}
	return nil
}
