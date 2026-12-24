package httpapi

import (
	"net/http"

	"promptenhancer/internal/model"
)

func (a *api) listGroups(w http.ResponseWriter, _ *http.Request, uid string) {
	items, err := a.deps.Groups.List(uid)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, items, "")
}

func (a *api) createGroup(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.GroupWrite
	if !decode(w, r, &in) {
		return
	}
	item, err := a.deps.Groups.Create(uid, in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusCreated, item, "")
}

func (a *api) updateGroup(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.GroupWrite
	if !decode(w, r, &in) {
		return
	}
	item, err := a.deps.Groups.Update(uid, r.PathValue("id"), in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, item, "")
}

func (a *api) deleteGroup(w http.ResponseWriter, r *http.Request, uid string) {
	if err := a.deps.Groups.Delete(uid, r.PathValue("id")); err != nil {
		failure(w, err)
		return
	}
	noContent(w)
}
