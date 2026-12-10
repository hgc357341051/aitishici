package httpapi

import (
	"net/http"

	"promptenhancer/internal/model"
)

func (a *api) listScenes(w http.ResponseWriter, _ *http.Request, uid string) {
	list, note, err := a.deps.Scenes.List(uid)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, list, note)
}

func (a *api) getScene(w http.ResponseWriter, r *http.Request, uid string) {
	item, err := a.deps.Scenes.Get(uid, r.PathValue("id"))
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, item, "")
}

func (a *api) createScene(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.SceneWrite
	if !decode(w, r, &in) {
		return
	}
	item, err := a.deps.Scenes.Create(uid, in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusCreated, item, "")
}

func (a *api) updateScene(w http.ResponseWriter, r *http.Request, uid string) {
	var in model.SceneWrite
	if !decode(w, r, &in) {
		return
	}
	item, err := a.deps.Scenes.Update(uid, r.PathValue("id"), in)
	if err != nil {
		failure(w, err)
		return
	}
	success(w, http.StatusOK, item, "")
}

func (a *api) deleteScene(w http.ResponseWriter, r *http.Request, uid string) {
	if err := a.deps.Scenes.Delete(uid, r.PathValue("id")); err != nil {
		failure(w, err)
		return
	}
	noContent(w)
}
