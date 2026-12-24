package store

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sort"

	"promptenhancer/internal/model"
)

// GroupsFile 是 groups.json 的持久化结构；与 models.json 同目录、同 uid 隔离。
type GroupsFile struct {
	Version int                `json:"version"`
	Items   []model.ModelGroup `json:"items"`
}

// Groups 是分组仓储，只做读写与排序，不含业务规则。
type Groups struct{ root string }

func NewGroups(dataDir string) (*Groups, error) {
	root := filepath.Join(dataDir, "users")
	if err := os.MkdirAll(root, 0700); err != nil {
		return nil, err
	}
	return &Groups{root: root}, nil
}

func (s *Groups) path(uid string) string {
	return filepath.Join(UserDir(s.root, uid), "groups.json")
}

func (s *Groups) read(uid string) (GroupsFile, error) {
	out := GroupsFile{Version: 1, Items: []model.ModelGroup{}}
	data, err := os.ReadFile(s.path(uid))
	if errors.Is(err, os.ErrNotExist) {
		return out, nil
	}
	if err != nil {
		return out, err
	}
	var f GroupsFile
	if err = json.Unmarshal(data, &f); err != nil {
		return out, errors.New("groups.json 格式损坏")
	}
	if f.Version != 1 {
		return out, errors.New("groups.json 版本不匹配，拒绝读取")
	}
	if f.Items == nil {
		f.Items = []model.ModelGroup{}
	}
	return f, nil
}

func (s *Groups) write(uid string, f GroupsFile) error {
	f.Version = 1
	if f.Items == nil {
		f.Items = []model.ModelGroup{}
	}
	data, err := json.MarshalIndent(f, "", "  ")
	if err != nil {
		return err
	}
	return WriteFileAtomic(s.path(uid), data, 0600)
}

// Mutate 在文件锁内提供「读-改-原子写」原语。
func (s *Groups) Mutate(uid string, fn func(*GroupsFile) error) error {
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

// List 返回 sort_order 降序的稳定列表（同值按创建时间与 ID 兜底）。
func (s *Groups) List(uid string) ([]model.ModelGroup, error) {
	f, err := s.read(uid)
	if err != nil {
		return nil, err
	}
	// 用 make 而非 append(nil, ...)，保证空列表序列化为 [] 而不是 null。
	items := make([]model.ModelGroup, 0, len(f.Items))
	items = append(items, f.Items...)
	sort.Slice(items, func(i, j int) bool {
		if items[i].SortOrder != items[j].SortOrder {
			return items[i].SortOrder > items[j].SortOrder
		}
		if items[i].CreatedAt != items[j].CreatedAt {
			return items[i].CreatedAt < items[j].CreatedAt
		}
		return items[i].ID < items[j].ID
	})
	return items, nil
}
