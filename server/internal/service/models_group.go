package service

import (
	"promptenhancer/internal/model"
	"promptenhancer/internal/secrets"
	"promptenhancer/internal/store"
)

// List 的 groupID 为 nil 表示不过滤；非 nil 空串表示只看未分组。
// 密钥掩码与解密失败标记在此统一生成，避免各调用点重复。
func (s *ModelService) List(uid string, groupID *string) ([]model.ModelView, error) {
	items, err := s.store.List(uid)
	if err != nil {
		return nil, err
	}
	views := make([]model.ModelView, 0, len(items))
	for _, item := range items {
		if groupID != nil && item.GroupID != *groupID {
			continue
		}
		masked := "[密钥需重新录入]"
		if !item.DecryptFailed {
			masked = secrets.Mask(item.APIKeyPlain)
		}
		views = append(views, item.View(masked))
	}
	return views, nil
}

// validateGroupID 拒绝指向不存在分组的归类；空串（未分组）永远合法。
func (s *ModelService) validateGroupID(uid, groupID string) error {
	if groupID == "" || s.groups == nil {
		return nil
	}
	if err := store.CheckName(groupID); err != nil {
		return model.NewError(model.CodeBadRequest, "group_id 不合法")
	}
	items, err := s.groups.List(uid)
	if err != nil {
		return err
	}
	for _, g := range items {
		if g.ID == groupID {
			return nil
		}
	}
	return model.NewError(model.CodeBadRequest, "分组不存在或已被删除")
}
