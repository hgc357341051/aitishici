package store

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sort"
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

// sceneWire 是 scenes.json 的读取结构：新增字段用指针以区分「旧数据缺失」与「显式 0/false」。
// 旧版 scenes.json 缺 sort_order/show_in_workbench 时，分别回落 0 与 true（不隐藏既有组合）。
type sceneWire struct {
	ID              string `json:"id"`
	SceneKey        string `json:"scene_key"`
	SceneLabel      string `json:"scene_label"`
	TaskType        string `json:"task_type"`
	TaskLabel       string `json:"task_label"`
	Rules           string `json:"rules"`
	IsBuiltin       bool   `json:"is_builtin"`
	SortOrder       *int   `json:"sort_order"`
	ShowInWorkbench *bool  `json:"show_in_workbench"`
	CreatedAt       string `json:"created_at"`
	UpdatedAt       string `json:"updated_at"`
}

type scenesFileWire struct {
	Version int         `json:"version"`
	Items   []sceneWire `json:"items"`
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
	var wire scenesFileWire
	if json.Unmarshal(data, &wire) != nil || wire.Version != 1 {
		return ScenesFile{}, sceneStateCorrupt
	}
	f := ScenesFile{Version: wire.Version, Items: make([]model.Scene, 0, len(wire.Items))}
	for _, w := range wire.Items {
		item := model.Scene{
			ID: w.ID, SceneKey: w.SceneKey, SceneLabel: w.SceneLabel,
			TaskType: w.TaskType, TaskLabel: w.TaskLabel, Rules: w.Rules,
			IsBuiltin: w.IsBuiltin, ShowInWorkbench: true,
			CreatedAt: w.CreatedAt, UpdatedAt: w.UpdatedAt,
		}
		if w.SortOrder != nil {
			item.SortOrder = *w.SortOrder
		}
		if w.ShowInWorkbench != nil {
			item.ShowInWorkbench = *w.ShowInWorkbench
		}
		f.Items = append(f.Items, item)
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
	// 排序值降序（数字越大越靠前）；同值按创建时间、ID 稳定兜底，避免刷新后顺序漂移。
	sort.Slice(items, func(i, j int) bool {
		if items[i].SortOrder != items[j].SortOrder {
			return items[i].SortOrder > items[j].SortOrder
		}
		if items[i].CreatedAt != items[j].CreatedAt {
			return items[i].CreatedAt < items[j].CreatedAt
		}
		return items[i].ID < items[j].ID
	})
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
