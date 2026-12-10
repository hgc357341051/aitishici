package store

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"time"

	"promptenhancer/internal/model"
	"promptenhancer/internal/secrets"
)

// ModelsFile 是 models.json 的持久化结构；版本不匹配时拒绝读取。
type ModelsFile struct {
	Version int                 `json:"version"`
	Items   []model.ModelConfig `json:"items"`
}

// Models 是模型配置仓储，只做读写与加解密，不含业务规则。
type Models struct {
	root   string
	cipher secrets.Cipher
}

// NewModels 创建仓储并确保用户根目录存在。
func NewModels(dataDir string, cipher secrets.Cipher) (*Models, error) {
	root := filepath.Join(dataDir, "users")
	if err := os.MkdirAll(root, 0700); err != nil {
		return nil, err
	}
	return &Models{root: root, cipher: cipher}, nil
}

func (s *Models) path(uid string) string {
	return filepath.Join(UserDir(s.root, uid), "models.json")
}

// read 返回文件快照；文件不存在时返回空集合。
func (s *Models) read(uid string) (ModelsFile, error) {
	out := ModelsFile{Version: 1, Items: []model.ModelConfig{}}
	data, err := os.ReadFile(s.path(uid))
	if errors.Is(err, os.ErrNotExist) {
		return out, nil
	}
	if err != nil {
		return out, err
	}
	var f ModelsFile
	if err = json.Unmarshal(data, &f); err != nil {
		return out, errors.New("models.json 格式损坏")
	}
	if f.Version != 1 {
		return out, errors.New("models.json schema_version 不匹配，拒绝读取")
	}
	if f.Items == nil {
		f.Items = []model.ModelConfig{}
	}
	return f, nil
}

func (s *Models) write(uid string, f ModelsFile) error {
	f.Version = 1
	data, err := json.MarshalIndent(f, "", "  ")
	if err != nil {
		return err
	}
	return WriteFileAtomic(s.path(uid), data, 0600)
}

// Mutate 在文件锁内提供「读-改-原子写」原语；业务规则由 fn 提供。
func (s *Models) Mutate(uid string, fn func(*ModelsFile) error) error {
	lock, err := Acquire(s.path(uid))
	if err != nil {
		return err
	}
	defer lock.Release()
	f, err := s.read(uid)
	if err != nil {
		return err
	}
	if err = fn(&f); err != nil {
		return err
	}
	return s.write(uid, f)
}

// List 尝试解密每个 Key；解密失败只打标记，不删除、不生成空 Key。
func (s *Models) List(uid string) ([]model.ModelConfig, error) {
	f, err := s.read(uid)
	if err != nil {
		return nil, err
	}
	for i := range f.Items {
		plain, derr := s.cipher.Decrypt(f.Items[i].APIKey)
		if derr != nil {
			f.Items[i].DecryptFailed = true
			continue
		}
		f.Items[i].APIKeyPlain = plain
	}
	return f.Items, nil
}

// Get 读取单个模型；不存在返回 ErrNotFound。
func (s *Models) Get(uid, id string) (model.ModelConfig, error) {
	if err := checkName(id); err != nil {
		return model.ModelConfig{}, err
	}
	f, err := s.read(uid)
	if err != nil {
		return model.ModelConfig{}, err
	}
	for _, item := range f.Items {
		if item.ID == id {
			plain, derr := s.cipher.Decrypt(item.APIKey)
			if derr != nil {
				item.DecryptFailed = true
			} else {
				item.APIKeyPlain = plain
			}
			return item, nil
		}
	}
	return model.ModelConfig{}, ErrNotFound
}

// Seal 把明文 Key 加密为落盘形态；空串表示清空。
func (s *Models) Seal(plain string) (*model.CipherValue, error) {
	return s.cipher.Encrypt(plain)
}

// Touch 更新时间戳由服务层构造后调用 Mutate；此处只提供统一的当前时间。
func Now() string { return time.Now().Format(time.RFC3339) }
