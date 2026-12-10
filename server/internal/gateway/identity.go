// Package gateway 只做统一网关身份解析，不自建账号体系。
package gateway

import (
	"errors"
	"net/http"
	"regexp"
	"strings"
)

const HeaderUserID = "X-Trim-Userid"

var (
	ErrUnauthorized = errors.New("缺失或非法 X-Trim-Userid")
	uidPattern      = regexp.MustCompile(`^[0-9]+$`)
	namePattern     = regexp.MustCompile(`^[a-zA-Z0-9_-]{1,64}$`)
)

// Identity 是从网关 Header 解析出的身份；客户端自称 uid 一律忽略。
type Identity struct{ UID string }

// FromRequest 解析 uid：严格 [0-9]+；devUID 仅在本地开发非空。
func FromRequest(r *http.Request, devUID string) (Identity, error) {
	raw := strings.TrimSpace(r.Header.Get(HeaderUserID))
	if raw == "" && devUID != "" {
		raw = devUID
	}
	if !uidPattern.MatchString(raw) {
		return Identity{}, ErrUnauthorized
	}
	return Identity{UID: raw}, nil
}

// DirName 生成用户目录名，uid 已经过 [0-9]+ 校验。
func DirName(uid string) string { return "u_" + uid }

// Sanitize 校验服务端生成的路径片段；不合法直接拒绝，不做字符替换。
func Sanitize(component string) error {
	if !namePattern.MatchString(component) {
		return errors.New("非法路径片段，仅允许 [a-zA-Z0-9_-] 且长度 1-64")
	}
	return nil
}
