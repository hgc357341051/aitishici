package store

import (
	"errors"
	"path/filepath"
	"regexp"
)

var safeName = regexp.MustCompile(`^[a-zA-Z0-9_-]{1,64}$`)

var ErrNotFound = errors.New("resource not found")

// UserDir 由服务端按 uid 拼装，任何用户可控路径都不参与拼装。
func UserDir(root, uid string) string { return filepath.Join(root, "u_"+uid) }

// CheckName 防止路径穿越；id 来自 URL 参数，必须校验。
func CheckName(name string) error {
	if !safeName.MatchString(name) {
		return ErrNotFound
	}
	return nil
}

func checkName(name string) error { return CheckName(name) }
