package store

import (
	"errors"
	"os"
	"path/filepath"
	"time"
)

// FileLock 用 O_EXCL 独占创建锁文件，跨平台且不依赖 syscall.Flock。
type FileLock struct {
	path string
	file *os.File
}

// Acquire 最多等待 2 秒；超过 60 秒的陈旧锁视为残留并清理。
func Acquire(path string) (*FileLock, error) {
	lockPath := path + ".lock"
	if err := os.MkdirAll(filepath.Dir(lockPath), 0700); err != nil {
		return nil, err
	}
	for i := 0; i < 100; i++ {
		f, err := os.OpenFile(lockPath, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err == nil {
			return &FileLock{path: lockPath, file: f}, nil
		}
		if !errors.Is(err, os.ErrExist) {
			return nil, err
		}
		if fi, serr := os.Stat(lockPath); serr == nil && time.Since(fi.ModTime()) > 60*time.Second {
			if fi.Mode()&os.ModeSymlink != 0 {
				return nil, errors.New("锁文件为符号链接，拒绝清理")
			}
			if rerr := os.Remove(lockPath); rerr != nil && !errors.Is(rerr, os.ErrNotExist) {
				return nil, rerr
			}
		}
		time.Sleep(20 * time.Millisecond)
	}
	return nil, errors.New("获取文件锁超时")
}

// Release 到达静止：关闭句柄后再删除锁文件。
func (l *FileLock) Release() error {
	if l == nil || l.file == nil {
		return nil
	}
	closeErr := l.file.Close()
	removeErr := os.Remove(l.path)
	if closeErr != nil {
		return closeErr
	}
	if removeErr != nil && !errors.Is(removeErr, os.ErrNotExist) {
		return removeErr
	}
	return nil
}
