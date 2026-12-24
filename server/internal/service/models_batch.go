package service

import (
	"promptenhancer/internal/model"
	"promptenhancer/internal/store"
)

// normalizeBatchIDs 去重、校验 ID 合法性与批量上限；返回稳定顺序与查找集合。
// 上限沿用 maxModels：一次最多操作全部模型，不引入新的量级约束。
func normalizeBatchIDs(ids []string) ([]string, map[string]bool, error) {
	if len(ids) == 0 {
		return nil, nil, model.NewError(model.CodeBadRequest, "ids 不能为空")
	}
	order := make([]string, 0, len(ids))
	set := make(map[string]bool, len(ids))
	for _, id := range ids {
		if set[id] {
			continue
		}
		if err := store.CheckName(id); err != nil {
			return nil, nil, model.NewError(model.CodeBadRequest, "ids 含非法 ID")
		}
		order = append(order, id)
		set[id] = true
	}
	if len(order) > maxModels {
		return nil, nil, model.NewError(model.CodeBadRequest, "ids 最多 30 项")
	}
	return order, set, nil
}

// batchMutate 在单次文件锁内完成整批变更，避免逐条请求产生中间态与重复加解密。
// apply 返回 false 表示删除该条；未命中的 ID 只记入 Failed，不中断同批其他条目。
func (s *ModelService) batchMutate(uid string, ids []string, apply func(*model.ModelConfig) bool) (model.BatchResult, error) {
	order, set, err := normalizeBatchIDs(ids)
	result := model.BatchResult{Failed: []model.BatchFailure{}}
	if err != nil {
		return result, err
	}
	err = s.store.Mutate(uid, func(f *store.ModelsFile) error {
		kept := make([]model.ModelConfig, 0, len(f.Items))
		found := make(map[string]bool, len(order))
		for i := range f.Items {
			if !set[f.Items[i].ID] {
				kept = append(kept, f.Items[i])
				continue
			}
			cfg := f.Items[i]
			found[cfg.ID] = true
			result.Succeeded++
			if apply(&cfg) {
				cfg.UpdatedAt = store.Now()
				kept = append(kept, cfg)
			}
		}
		f.Items = kept
		for _, id := range order {
			if !found[id] {
				result.Failed = append(result.Failed, model.BatchFailure{ID: id, Reason: "模型不存在或已被删除"})
			}
		}
		return nil
	})
	if err != nil {
		return model.BatchResult{Failed: []model.BatchFailure{}}, mapNotFound(err)
	}
	return result, nil
}

// BatchDelete 批量删除；删除不可恢复，历史记录由 sessions 独立保存。
func (s *ModelService) BatchDelete(uid string, ids []string) (model.BatchResult, error) {
	return s.batchMutate(uid, ids, func(*model.ModelConfig) bool { return false })
}

// BatchSetEnabled 批量启用/禁用；false 会显式落盘，旧数据 nil 仍按启用处理。
func (s *ModelService) BatchSetEnabled(uid string, ids []string, enabled bool) (model.BatchResult, error) {
	return s.batchMutate(uid, ids, func(cfg *model.ModelConfig) bool {
		cfg.Enabled = boolPtr(enabled)
		return true
	})
}

// BatchSetGroup 批量归类；空串表示移回未分组，目标分组不存在时整批拒绝。
func (s *ModelService) BatchSetGroup(uid, groupID string, ids []string) (model.BatchResult, error) {
	if err := s.validateGroupID(uid, groupID); err != nil {
		return model.BatchResult{Failed: []model.BatchFailure{}}, err
	}
	return s.batchMutate(uid, ids, func(cfg *model.ModelConfig) bool {
		cfg.GroupID = groupID
		return true
	})
}
