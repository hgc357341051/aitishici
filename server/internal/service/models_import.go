package service

import (
	"errors"
	"fmt"
	"strings"

	"promptenhancer/internal/model"
)

// maxModels 与前端 MAX_MODELS 一致；批量导入同样受此上限约束。
const maxModels = 30

// configKey 判定「同一供应商下的同一模型」是否已配置；前后端同规则。
func configKey(baseURL, modelName string) string {
	return strings.TrimRight(strings.TrimSpace(baseURL), "/") + "|" + modelName
}

// ImportModels 按「同一供应商 + 一批模型名」一次创建多条模型配置。
// 已配置的 (base_url, model_name) 直接拒绝，避免同供应商重复条目；
// 已有模型数参与 30 上限判定；显示名冲突自动加序号后缀；
// 任一条失败已写入的不回滚，返回 created/failed 明细让前端如实呈现部分成功结果。
func (s *ModelService) ImportModels(uid string, base model.ModelWrite, modelNames []string) (model.ImportResult, error) {
	if len(modelNames) == 0 {
		return model.ImportResult{}, model.NewError(model.CodeBadRequest, "model_names 不能为空")
	}
	result := model.ImportResult{Created: []model.ModelView{}, Failed: []model.ImportFailure{}}
	// 导入由「保存」触发：先整批校验完整高级配置，任一非法则 0 条创建，
	// 不出现「部分导入了但配置错」的半成品状态。model_name/name 用占位值，
	// 因为这两项由每条上游模型名覆盖。
	probe := base
	placeholder := "import-probe"
	probe.ModelName, probe.Name = &placeholder, &placeholder
	if _, err := normalizeWrite(probe, nil); err != nil {
		return result, err
	}
	if base.GroupID != nil {
		if err := s.validateGroupID(uid, *base.GroupID); err != nil {
			return result, err
		}
	}
	existing, err := s.store.List(uid)
	if err != nil {
		return result, err
	}
	seen := make(map[string]bool, len(existing))
	for _, m := range existing {
		seen[configKey(m.BaseURL, m.ModelName)] = true
	}
	baseURL := ""
	if base.BaseURL != nil {
		baseURL = *base.BaseURL
	}
	for _, rawName := range modelNames {
		name := strings.TrimSpace(rawName)
		if name == "" {
			continue
		}
		if len(existing)+len(result.Created) >= maxModels {
			result.Failed = append(result.Failed, model.ImportFailure{ModelName: name, Reason: "已达 30 个模型上限"})
			continue
		}
		key := configKey(baseURL, name)
		if seen[key] {
			result.Failed = append(result.Failed, model.ImportFailure{ModelName: name, Reason: "该供应商下已添加此模型"})
			continue
		}
		item, err := s.importOne(uid, base, name)
		if err != nil {
			var ae *model.AppError
			if errors.As(err, &ae) && ae.Code == model.CodeConflict {
				item, err = s.importOneWithSuffix(uid, base, name)
			}
			if err != nil {
				result.Failed = append(result.Failed, model.ImportFailure{ModelName: name, Reason: err.Error()})
				continue
			}
		}
		seen[key] = true
		result.Created = append(result.Created, item)
	}
	if len(result.Created) == 0 && len(result.Failed) > 0 {
		return result, model.NewError(model.CodeConflict, "全部导入失败："+result.Failed[0].Reason)
	}
	return result, nil
}

func (s *ModelService) importOne(uid string, base model.ModelWrite, modelName string) (model.ModelView, error) {
	in := base
	mn := modelName
	in.ModelName = &mn
	display := displayNameFor(modelName)
	in.Name = &display
	return s.Create(uid, in)
}

// importOneWithSuffix 在显示名冲突时自动尝试 name-2..name-9；仍冲突则放弃该条。
// 后缀只改显示名，model_name 保持上游原值；截到 47 字符留后缀空间（Create 校验 ≤50）。
func (s *ModelService) importOneWithSuffix(uid string, base model.ModelWrite, modelName string) (model.ModelView, error) {
	runes := []rune(displayNameFor(modelName))
	if len(runes) > 47 {
		runes = runes[:47]
	}
	for n := 2; n <= 9; n++ {
		in := base
		mn := modelName
		in.ModelName = &mn
		display := fmt.Sprintf("%s-%d", string(runes), n)
		in.Name = &display
		item, err := s.Create(uid, in)
		if err == nil {
			return item, nil
		}
		var ae *model.AppError
		if errors.As(err, &ae) && ae.Code != model.CodeConflict {
			return model.ModelView{}, err
		}
	}
	return model.ModelView{}, model.NewError(model.CodeConflict, "显示名称冲突且自动改名失败")
}

// displayNameFor 用模型名作显示名；模型名超长时截断到 50 字符（Create 校验上限）。
func displayNameFor(modelName string) string {
	r := []rune(modelName)
	if len(r) <= 50 {
		return modelName
	}
	return string(r[:50])
}
