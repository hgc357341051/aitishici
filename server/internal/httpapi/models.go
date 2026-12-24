package httpapi

import (
	"net/http"

	"promptenhancer/internal/model"
	"promptenhancer/internal/service"
)

func (a *api) listModels(w http.ResponseWriter, r *http.Request, uid string) {
	// group_id 参数存在即筛选；空值专指未分组，与「不传 = 全部」严格区分。
	var groupID *string
	if r.URL.Query().Has("group_id") {
		v := r.URL.Query().Get("group_id")
		groupID = &v
	}
	items, err := a.deps.Models.List(uid, groupID)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, items, "")
}

func (a *api) createModel(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.ModelWrite
	if !decode(w, r, &in) {
		return
	}
	view, err := a.deps.Models.Create(uid, in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusCreated, view, "")
}

func (a *api) updateModel(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.ModelWrite
	if !decode(w, r, &in) {
		return
	}
	view, err := a.deps.Models.Update(uid, r.PathValue("id"), in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, view, "")
}

func (a *api) deleteModel(w http.ResponseWriter, r *http.Request, uid string) {
	if err := a.deps.Models.Delete(uid, r.PathValue("id")); err != nil {
		failure(w, err)
		return
	}
	noContent(w)
}

// testModel 的上游失败是业务结果：HTTP 200 + ok=false。
func (a *api) testModel(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.TestRequest
	if !decode(w, r, &in) {
		return
	}
	result, err := a.deps.Models.Test(uid, in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, result, "")
}

// availableModels 的上游失败是业务结果：HTTP 200 + ok=false + message。
func (a *api) availableModels(w http.ResponseWriter, r *http.Request, uid string) {
	list, err := a.deps.Models.AvailableModels(uid, r.PathValue("id"))
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, list, "")
}

// inlineAvailableModels 用未保存的内联配置拉上游列表（新增模型批量导入前预览）。
func (a *api) inlineAvailableModels(w http.ResponseWriter, r *http.Request, _ string) {
	var in service.CatalogRequest
	if !decode(w, r, &in) {
		return
	}
	list, err := a.deps.Models.AvailableModelsInline("", in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, list, "")
}

// importModels 批量创建：同一供应商配置 + 一批模型名，部分成功合法。
func (a *api) importModels(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.ImportRequest
	if !decode(w, r, &in) {
		return
	}
	result, err := a.deps.Models.ImportModels(uid, in.Base, in.ModelNames)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, result, "")
}
