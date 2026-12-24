package httpapi

import (
	"net/http"

	"promptenhancer/internal/model"
)

// 批量动作是单一职责子资源，与 POST /models/import 同范式；
// 单条切换复用 PATCH /models/{id} 的 enabled 字段，不新增端点。

type batchIDsRequest struct {
	IDs []string `json:"ids"`
}

type batchStatusRequest struct {
	IDs     []string `json:"ids"`
	Enabled *bool    `json:"enabled"`
}

type batchGroupRequest struct {
	IDs     []string `json:"ids"`
	GroupID *string  `json:"group_id"`
}

func (a *api) batchDeleteModels(w http.ResponseWriter, r *http.Request, uid string) {
	var in batchIDsRequest
	if !decode(w, r, &in) {
		return
	}
	result, err := a.deps.Models.BatchDelete(uid, in.IDs)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, result, "")
}

func (a *api) batchSetModelStatus(w http.ResponseWriter, r *http.Request, uid string) {
	var in batchStatusRequest
	if !decode(w, r, &in) {
		return
	}
	if in.Enabled == nil {
		failure(w, model.NewError(model.CodeBadRequest, "enabled 不能为空"))
		return
	}
	result, err := a.deps.Models.BatchSetEnabled(uid, in.IDs, *in.Enabled)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, result, "")
}

func (a *api) batchSetModelGroup(w http.ResponseWriter, r *http.Request, uid string) {
	var in batchGroupRequest
	if !decode(w, r, &in) {
		return
	}
	if in.GroupID == nil {
		failure(w, model.NewError(model.CodeBadRequest, "group_id 不能为空"))
		return
	}
	result, err := a.deps.Models.BatchSetGroup(uid, *in.GroupID, in.IDs)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, result, "")
}
