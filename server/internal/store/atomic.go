package store

import (
	"os"
	"path/filepath"
	"runtime"
)

// WriteFileAtomic 模拟单文件事务：同目录临时文件 → fsync → rename → 目录 fsync。
// 任一步失败保留旧文件。调用方必须先持有该文件的锁。
func WriteFileAtomic(path string, data []byte, perm os.FileMode) error {
	dir := filepath.Dir(path)
	if err := os.MkdirAll(dir, 0700); err != nil {
		return err
	}
	tmp, err := os.CreateTemp(dir, ".tmp-")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	ok := false
	defer func() {
		if !ok {
			// 临时文件由本进程独占创建；仍先 lstat 排除符号链接再删除。
			if fi, lerr := os.Lstat(tmpName); lerr == nil && fi.Mode()&os.ModeSymlink == 0 {
				_ = os.Remove(tmpName)
			}
		}
	}()
	if err = tmp.Chmod(perm); err != nil {
		_ = tmp.Close()
		return err
	}
	if _, err = tmp.Write(data); err != nil {
		_ = tmp.Close()
		return err
	}
	if err = tmp.Sync(); err != nil {
		_ = tmp.Close()
		return err
	}
	if err = tmp.Close(); err != nil {
		return err
	}
	if err = os.Rename(tmpName, path); err != nil {
		return err
	}
	ok = true
	// Windows 不支持对目录句柄执行 fsync；部署环境 Linux 完整执行。
	if runtime.GOOS == "windows" {
		return nil
	}
	parent, err := os.Open(dir)
	if err != nil {
		return err
	}
	defer parent.Close()
	return parent.Sync()
}
