package service

import (
	"errors"
	"fmt"
	"regexp"
	"strings"
	"unicode/utf8"

	"promptenhancer/internal/model"
	"promptenhancer/internal/store"
)

const maxScenes = 100

var sceneKeyPattern = regexp.MustCompile(`^[a-z][a-z0-9_]{1,63}$`)

// SceneService 承载场景 CRUD、唯一键校验与动态提示词解析。
type SceneService struct{ store *store.Scenes }

func NewScenes(repo *store.Scenes) *SceneService {
	return &SceneService{store: repo}
}

// List 返回 items/fallback；兜底原因放进信封 message，不改文件。
func (s *SceneService) List(uid string) (model.SceneList, string, error) {
	snap, err := s.store.Load(uid)
	if err != nil {
		return model.SceneList{}, "", err
	}
	message := ""
	if snap.Fallback {
		message = snap.Reason
	}
	return model.SceneList{Items: snap.Items, Fallback: snap.Fallback}, message, nil
}

func (s *SceneService) Get(uid, id string) (model.Scene, error) {
	if err := store.CheckName(id); err != nil {
		return model.Scene{}, mapNotFound(err)
	}
	snap, err := s.store.Load(uid)
	if err != nil {
		return model.Scene{}, err
	}
	for _, item := range snap.Items {
		if item.ID == id {
			return item, nil
		}
	}
	return model.Scene{}, model.NewError(model.CodeNotFound, "资源不存在或不属于当前用户")
}

func (s *SceneService) Create(uid string, in model.SceneWrite) (model.Scene, error) {
	item, err := normalizeSceneWrite(in, nil, true)
	if err != nil {
		return model.Scene{}, err
	}
	item.ID, err = model.NewID()
	if err != nil {
		return model.Scene{}, err
	}
	item.CreatedAt, item.UpdatedAt = store.Now(), store.Now()
	err = s.store.Mutate(uid, func(f *store.ScenesFile) error {
		if len(f.Items) >= maxScenes {
			return model.NewError(model.CodeBadRequest, "场景数量已达上限 100")
		}
		if hasSceneKey(f.Items, item.SceneKey, item.TaskType, "") {
			return model.NewError(model.CodeSceneConflict, "场景/任务组合已存在")
		}
		// 新增组合默认排在现有最高排序值之前，确保「新增组合」保存后立刻出现在
		// 场景列表与增强工作台顶部；显式传 sort_order 时尊重用户指定值。
		if in.SortOrder == nil {
			maxOrder := 0
			for _, existing := range f.Items {
				if existing.SortOrder > maxOrder {
					maxOrder = existing.SortOrder
				}
			}
			item.SortOrder = maxOrder + 1
			if item.SortOrder > model.SceneSortOrderMax {
				item.SortOrder = model.SceneSortOrderMax
			}
		}
		if in.ShowInWorkbench == nil {
			item.ShowInWorkbench = true
		}
		f.Items = append(f.Items, item)
		return nil
	})
	return item, mapSceneStoreError(err)
}

func (s *SceneService) Update(uid, id string, in model.SceneWrite) (model.Scene, error) {
	if err := store.CheckName(id); err != nil {
		return model.Scene{}, mapNotFound(err)
	}
	var updated model.Scene
	err := s.store.Mutate(uid, func(f *store.ScenesFile) error {
		idx := -1
		for i := range f.Items {
			if f.Items[i].ID == id {
				idx = i
				break
			}
		}
		if idx < 0 {
			return errNotFound
		}
		base := f.Items[idx]
		item, err := normalizeSceneWrite(in, &base, false)
		if err != nil {
			return err
		}
		if hasSceneKey(f.Items, item.SceneKey, item.TaskType, id) {
			return model.NewError(model.CodeSceneConflict, "场景/任务组合已存在")
		}
		item.ID = base.ID
		item.IsBuiltin = base.IsBuiltin
		item.CreatedAt = base.CreatedAt
		item.UpdatedAt = store.Now()
		f.Items[idx] = item
		updated = item
		return nil
	})
	return updated, mapSceneStoreError(err)
}

func (s *SceneService) Delete(uid, id string) error {
	if err := store.CheckName(id); err != nil {
		return mapNotFound(err)
	}
	err := s.store.Mutate(uid, func(f *store.ScenesFile) error {
		for i, item := range f.Items {
			if item.ID == id {
				f.Items = append(f.Items[:i], f.Items[i+1:]...)
				return nil
			}
		}
		return errNotFound
	})
	return mapSceneStoreError(err)
}

// Resolve 实现 enhancer.SceneResolver：动态匹配组合；不可用时回落对应内置规则模板。
func (s *SceneService) Resolve(uid, sceneKey, taskType string) (model.ScenePrompt, error) {
	if sceneKey == "" {
		sceneKey = "general"
	}
	if taskType == "" {
		taskType = model.TaskTypeEnhance
	}
	snap, err := s.store.Load(uid)
	if err != nil {
		return model.ScenePrompt{}, err
	}
	if !snap.Usable {
		return defaultPrompt(sceneKey, taskType), nil
	}
	for _, item := range snap.Items {
		if item.SceneKey == sceneKey && item.TaskType == taskType {
			rules := item.Rules
			fallback := snap.Fallback
			if strings.TrimSpace(rules) == "" || model.ValidateSceneRules(rules) != nil {
				rules = model.BuiltinRulesFor(item.TaskType)
				fallback = true
			}
			return model.ScenePrompt{
				SceneKey: item.SceneKey, SceneLabel: item.SceneLabel,
				TaskType: item.TaskType, TaskLabel: item.TaskLabel,
				Rules: rules, Fallback: fallback,
			}, nil
		}
	}
	return model.ScenePrompt{}, model.NewError(model.CodeUnsupported,
		fmt.Sprintf("场景/任务组合 %s/%s 不存在或已被删除，请去场景与模板新建", sceneKey, taskType))
}

func defaultPrompt(sceneKey, taskType string) model.ScenePrompt {
	sceneLabel := "通用"
	if sceneKey == "development" {
		sceneLabel = "开发"
	}
	taskLabel := "通用"
	switch taskType {
	case model.TaskTypePolish:
		taskLabel = "润色增强"
	case model.TaskTypeEnhance:
		taskLabel = "提示词增强"
	}
	return model.ScenePrompt{
		SceneKey: sceneKey, SceneLabel: sceneLabel, TaskType: taskType, TaskLabel: taskLabel,
		Rules: model.BuiltinRulesFor(taskType), Fallback: true,
	}
}

func normalizeSceneWrite(in model.SceneWrite, base *model.Scene, creating bool) (model.Scene, error) {
	var out model.Scene
	if base != nil {
		out = *base
	}
	if creating && (in.SceneKey == nil || in.SceneLabel == nil || in.TaskType == nil || in.TaskLabel == nil) {
		return out, model.NewError(model.CodeBadRequest, "scene_key/scene_label/task_type/task_label 必填")
	}
	if in.SceneKey != nil {
		out.SceneKey = *in.SceneKey
	}
	if in.SceneLabel != nil {
		out.SceneLabel = *in.SceneLabel
	}
	if in.TaskType != nil {
		out.TaskType = *in.TaskType
	}
	if in.TaskLabel != nil {
		out.TaskLabel = *in.TaskLabel
	}
	if in.Rules != nil {
		out.Rules = *in.Rules
	}
	if in.SortOrder != nil {
		out.SortOrder = *in.SortOrder
	}
	if in.ShowInWorkbench != nil {
		out.ShowInWorkbench = *in.ShowInWorkbench
	}
	if err := validateSceneFields(out); err != nil {
		return out, err
	}
	return out, nil
}

func validateSceneFields(item model.Scene) error {
	if !sceneKeyPattern.MatchString(item.SceneKey) {
		return model.NewError(model.CodeInvalidRules, "scene_key 不合法：需匹配 ^[a-z][a-z0-9_]{1,63}$")
	}
	if !sceneKeyPattern.MatchString(item.TaskType) {
		return model.NewError(model.CodeInvalidRules, "task_type 不合法：需匹配 ^[a-z][a-z0-9_]{1,63}$")
	}
	if utf8.RuneCountInString(item.SceneLabel) < 1 || utf8.RuneCountInString(item.SceneLabel) > 30 {
		return model.NewError(model.CodeInvalidRules, "scene_label 长度必须在 1-30 字符之间")
	}
	if utf8.RuneCountInString(item.TaskLabel) < 1 || utf8.RuneCountInString(item.TaskLabel) > 30 {
		return model.NewError(model.CodeInvalidRules, "task_label 长度必须在 1-30 字符之间")
	}
	if err := validateLabel("scene_label", item.SceneLabel); err != nil {
		return err
	}
	if err := validateLabel("task_label", item.TaskLabel); err != nil {
		return err
	}
	if item.SortOrder < model.SceneSortOrderMin || item.SortOrder > model.SceneSortOrderMax {
		return model.NewError(model.CodeInvalidRules, "sort_order 必须在 -100000..100000 之间")
	}
	return model.ValidateSceneRules(item.Rules)
}

// validateLabel 防止显示名把标题/占位符/换行带进固定骨架。
func validateLabel(name, value string) error {
	if strings.Contains(value, "{{") || strings.ContainsAny(value, "\r\n") {
		return model.NewError(model.CodeInvalidRules, name+" 不得包含模板占位符或换行")
	}
	for _, heading := range []string{"## ①", "## ②", "## ③", "## ④", "## ⑤", "## ⑥"} {
		if strings.Contains(value, heading) {
			return model.NewError(model.CodeInvalidRules, name+" 不得包含六节标题字面量")
		}
	}
	return nil
}

func hasSceneKey(items []model.Scene, sceneKey, taskType, excludeID string) bool {
	for _, item := range items {
		if item.ID != excludeID && item.SceneKey == sceneKey && item.TaskType == taskType {
			return true
		}
	}
	return false
}

func mapSceneStoreError(err error) error {
	if err == nil {
		return nil
	}
	if errors.Is(err, store.ErrSceneFileCorrupt) {
		return model.NewError(model.CodeInternal, "场景文件损坏，无法写入，请检查数据目录")
	}
	return mapNotFound(err)
}
