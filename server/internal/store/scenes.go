package store

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"time"

	"promptenhancer/internal/model"
)

// ErrSceneFileCorrupt 表示 scenes.json 已存在但不可安全读写，绝不静默覆盖。
var ErrSceneFileCorrupt = errors.New("scenes.json corrupt or version mismatch")

// ScenesFile 是 scenes.json 的持久化结构，版本与 schema_version.json 独立。
type ScenesFile struct {
	Version int           `json:"version"`
	Items   []model.Scene `json:"items"`
}

type sceneState int

const (
	sceneStateValid sceneState = iota
	sceneStateMissing
	sceneStateEmpty
	sceneStateCorrupt
)

// SceneSnapshot 是一次读取的完整事实：items、兜底标记、提示与是否仍有可用组合。
type SceneSnapshot struct {
	Items    []model.Scene
	Fallback bool
	Reason   string
	Usable   bool
}

// Scenes 是 scenes.json 仓储；只做读写、种子与兜底判定，不含业务规则。
type Scenes struct{ root string }

func NewScenes(dataDir string) (*Scenes, error) {
	root := filepath.Join(dataDir, "users")
	if err := os.MkdirAll(root, 0700); err != nil {
		return nil, err
	}
	return &Scenes{root: root}, nil
}

func (s *Scenes) path(uid string) string {
	return filepath.Join(UserDir(s.root, uid), "scenes.json")
}

// readLocked 必须在持有锁时调用：文件存在但内容异常时返回 corrupt，不改写文件。
func (s *Scenes) readLocked(uid string) (ScenesFile, sceneState) {
	data, err := os.ReadFile(s.path(uid))
	if errors.Is(err, os.ErrNotExist) {
		return ScenesFile{Version: 1, Items: []model.Scene{}}, sceneStateMissing
	}
	if err != nil {
		return ScenesFile{}, sceneStateCorrupt
	}
	var f ScenesFile
	if json.Unmarshal(data, &f) != nil || f.Version != 1 {
		return ScenesFile{}, sceneStateCorrupt
	}
	if f.Items == nil {
		f.Items = []model.Scene{}
	}
	if len(f.Items) == 0 {
		return f, sceneStateEmpty
	}
	return f, sceneStateValid
}

func (s *Scenes) writeLocked(uid string, f ScenesFile) error {
	f.Version = 1
	if f.Items == nil {
		f.Items = []model.Scene{}
	}
	data, err := json.MarshalIndent(f, "", "  ")
	if err != nil {
		return err
	}
	return WriteFileAtomic(s.path(uid), data, 0600)
}

// seedLocked 仅在「文件不存在」时写入 BuiltinSceneSpecs() 的种子；文件存在（含 items=[]）绝不补种。
func (s *Scenes) seedLocked(uid string) (ScenesFile, error) {
	f := ScenesFile{Version: 1, Items: []model.Scene{}}
	now := time.Now().Format(time.RFC3339)
	for _, spec := range model.BuiltinSceneSpecs() {
		id, err := model.NewID()
		if err != nil {
			return f, err
		}
		spec.ID = id
		spec.CreatedAt, spec.UpdatedAt = now, now
		f.Items = append(f.Items, spec)
	}
	if err := s.writeLocked(uid, f); err != nil {
		return f, err
	}
	return f, nil
}

// Load 返回列表与兜底事实；缺文件时首次种子，损坏/空文件不改写、只回落。
func (s *Scenes) Load(uid string) (SceneSnapshot, error) {
	lock, err := Acquire(s.path(uid))
	if err != nil {
		return SceneSnapshot{}, err
	}
	defer lock.Release()
	f, state := s.readLocked(uid)
	switch state {
	case sceneStateMissing:
		seeded, seedErr := s.seedLocked(uid)
		if seedErr != nil {
			return SceneSnapshot{}, seedErr
		}
		return snapshot(seeded, true, "首次初始化场景与模板，当前使用内置默认规则", true), nil
	case sceneStateEmpty:
		return snapshot(f, true, "场景列表为空，当前使用内置默认规则", false), nil
	case sceneStateCorrupt:
		return snapshot(ScenesFile{}, true, "场景文件损坏或版本不匹配，当前使用内置默认规则", false), nil
	}
	if hasBlankRules(f.Items) {
		return snapshot(f, true, "存在空白工作规则，当前使用内置默认规则", true), nil
	}
	if hasInvalidRules(f.Items) {
		return snapshot(f, true, "场景工作规则含非法内容，当前使用内置默认规则", true), nil
	}
	return snapshot(f, false, "", true), nil
}

func hasBlankRules(items []model.Scene) bool {
	for _, item := range items {
		if strings.TrimSpace(item.Rules) == "" {
			return true
		}
	}
	return false
}

func hasInvalidRules(items []model.Scene) bool {
	for _, item := range items {
		if model.ValidateSceneRules(item.Rules) != nil {
			return true
		}
	}
	return false
}

func snapshot(f ScenesFile, fallback bool, reason string, usable bool) SceneSnapshot {
	items := append([]model.Scene(nil), f.Items...)
	if items == nil {
		items = []model.Scene{}
	}
	return SceneSnapshot{Items: items, Fallback: fallback, Reason: reason, Usable: usable}
}

// Mutate 在文件锁内提供「读-改-原子写」原语；业务规则由 fn 提供。
func (s *Scenes) Mutate(uid string, fn func(*ScenesFile) error) error {
	lock, err := Acquire(s.path(uid))
	if err != nil {
		return err
	}
	defer lock.Release()
	f, state := s.readLocked(uid)
	switch state {
	case sceneStateMissing:
		if f, err = s.seedLocked(uid); err != nil {
			return err
		}
	case sceneStateCorrupt:
		return ErrSceneFileCorrupt
	}
	if err = fn(&f); err != nil {
		return err
	}
	return s.writeLocked(uid, f)
}
