package main

import (
	"bytes"
	"context"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net/url"
	"path"
	"strings"
	"unicode"
)

const gameRoot = "Games/xbox360/Beatles-Rock-Band"

type gameFile struct {
	Name string
	Size int64
}
type item struct {
	Name     string
	Type     int
	FileSize int64
}

func (i item) dir() bool { return i.Type&16 != 0 }

type listing map[string]item

func remote(folder string) url.Values {
	return url.Values{"knownfolderid": {"DevelopmentFiles"}, "path": {"\\" + strings.ReplaceAll(folder, "/", "\\")}}
}
func (p *portal) list(ctx context.Context, folder string) (listing, error) {
	var res struct{ Items []item }
	if err := p.get(ctx, filesAPI+"files", remote(folder), &res); err != nil {
		return nil, fmt.Errorf("Reading Xbox game folder: %w", err)
	}
	if res.Items == nil {
		return nil, errors.New("Device Portal did not return a folder listing.")
	}
	m := listing{}
	for _, e := range res.Items {
		m[strings.ToLower(e.Name)] = e
	}
	return m, nil
}

func safeName(name string) bool {
	if len(name) > 190 || len(strings.Split(name, "/")) > 33 || path.Clean(name) != name {
		return false
	}
	for _, s := range strings.Split(name, "/") {
		if s == "" || strings.HasSuffix(s, ".") || strings.HasSuffix(s, " ") || strings.ContainsAny(s, "\\:*?\"<>|") || strings.IndexFunc(s, unicode.IsControl) != -1 {
			return false
		}
		word := strings.ToUpper(strings.Split(s, ".")[0])
		if word == "AUX" || word == "NUL" || word == "CON" || word == "PRN" || (len(word) == 4 && (word[:3] == "COM" || word[:3] == "LPT") && word[3] >= '1' && word[3] <= '9') {
			return false
		}
	}
	switch strings.ToLower(path.Ext(name)) {
	case ".zip", ".7z", ".rar", ".iso", ".key", ".pem", ".pfx", ".appx":
		return false
	}
	return true
}
func validate(files []gameFile) error {
	if len(files) == 0 {
		return nil
	}
	if len(files) > 50000 {
		return errors.New("Choose only the game folder.")
	}
	var total int64
	names := map[string]bool{}
	dirs := map[string]bool{}
	ark, hdr, xex := false, false, false
	for _, f := range files {
		key := strings.ToLower(f.Name)
		if !safeName(f.Name) || names[key] || dirs[key] || f.Size < 0 || f.Size >= 1<<32 {
			return errors.New("Invalid or duplicate game file. Select the original game folder.")
		}
		for dir := path.Dir(key); dir != "."; dir = path.Dir(dir) {
			if names[dir] {
				return errors.New("Conflicting files in the selected folder.")
			}
			dirs[dir] = true
		}
		names[key] = true
		total += f.Size
		if total > 12<<30 {
			return errors.New("The selected folder exceeds 12 GB. Select only the game.")
		}
		if key == "default.xex" && f.Size >= 24 {
			xex = true
		}
		if key == "gen/main_xbox.hdr" && f.Size > 0 {
			hdr = true
		}
		if path.Dir(key) == "gen" && path.Ext(key) == ".ark" && f.Size > 0 {
			ark = true
		}
	}
	if !xex || !hdr || !ark {
		return errors.New("Choose the complete game with default.xex and its gen folder.")
	}
	return nil
}

func (p *portal) folder(ctx context.Context, dir string, create bool) (listing, error) {
	parent := ""
	for _, leaf := range strings.Split(dir, "/") {
		l, err := p.list(ctx, parent)
		if err != nil {
			return nil, err
		}
		entry, ok := l[strings.ToLower(leaf)]
		if ok && !entry.dir() {
			return nil, errors.New("A file blocks the game folder. No files were replaced.")
		}
		if !ok {
			if !create {
				return nil, nil
			}
			q := remote(parent)
			q.Set("newfoldername", leaf)
			if err := p.post(ctx, filesAPI+"folder", q); err != nil {
				return nil, fmt.Errorf("Creating the game folder: %w", err)
			}
		}
		parent = path.Join(parent, leaf)
	}
	return p.list(ctx, dir)
}

func validTitle(data []byte, size int64) bool {
	if len(data) < 24 || string(data[:4]) != "XEX2" {
		return false
	}
	word := func(i int) int64 { return int64(binary.BigEndian.Uint32(data[i:])) }
	flags, h, count := word(4), word(8), word(20)
	if flags&1 == 0 || flags&120 != 0 || count > 4096 || h > size || 24+8*count > h || 24+8*count > int64(len(data)) {
		return false
	}
	for i := 0; i < int(count); i++ {
		if word(24+i*8) == 0x40006 {
			off := word(28 + i*8)
			return off >= 24+8*count && off+24 <= h && off+24 <= int64(len(data)) && word(int(off+12)) == 0x454108b1
		}
	}
	return false
}
func (p *portal) title(ctx context.Context, e item) error {
	q := remote(gameRoot)
	q.Set("filename", e.Name)
	stream, err := p.request(ctx, "GET", filesAPI+"file", q, nil, 0, "")
	if err != nil {
		return err
	}
	defer stream.Close()
	b, err := io.ReadAll(io.LimitReader(stream, 4<<20))
	if err != nil || !validTitle(b, e.FileSize) {
		return errors.New("The existing Xbox executable could not be verified as The Beatles: Rock Band. It was left untouched.")
	}
	return nil
}

var missing = errors.New("Game files missing on Xbox. Choose the ISO or extracted game folder and try again.")

func (p *portal) plan(ctx context.Context, files []gameFile) ([]int, error) {
	root, err := p.folder(ctx, gameRoot, false)
	if err != nil {
		return nil, err
	}
	if e, ok := root["default.xex"]; ok {
		if err = p.title(ctx, e); err != nil {
			return nil, err
		}
	}
	if len(files) == 0 {
		if root["default.xex"].FileSize == 0 || !root["gen"].dir() {
			return nil, missing
		}
		gen, err := p.list(ctx, gameRoot+"/gen")
		if err != nil {
			return nil, err
		}
		for name, e := range gen {
			if gen["main_xbox.hdr"].FileSize > 0 && strings.HasSuffix(name, ".ark") && e.FileSize > 0 {
				return []int{}, nil
			}
		}
		return nil, missing
	}
	todo := []int{}
	xex := -1
	cache := map[string]listing{".": root}
	for i, f := range files {
		dir := path.Dir(f.Name)
		list, seen := cache[dir]
		if !seen && root != nil {
			list, err = p.folder(ctx, gameRoot+"/"+dir, false)
			if err != nil {
				return nil, err
			}
			cache[dir] = list
		}
		if e, ok := list[strings.ToLower(path.Base(f.Name))]; ok {
			if e.dir() || e.FileSize != f.Size {
				return nil, fmt.Errorf("%s on Xbox differs in size or type. Back up the existing game folder and check it in Device Portal. Nothing was overwritten.", f.Name)
			}
			continue
		}
		if strings.EqualFold(f.Name, "default.xex") {
			xex = i
		} else {
			todo = append(todo, i)
		}
	}
	// Keep a partial first install out of the launcher's auto-start path.
	if xex >= 0 {
		todo = append(todo, xex)
	}
	return todo, nil
}
func (p *portal) put(ctx context.Context, f gameFile, data io.Reader) error {
	if !safeName(f.Name) {
		return errors.New("Invalid file name.")
	}
	if strings.EqualFold(f.Name, "default.xex") {
		header, e := io.ReadAll(io.LimitReader(data, 4<<20))
		if e != nil || !validTitle(header, f.Size) {
			return errors.New("Wrong Xbox 360 title. Check the selected game.")
		}
		data = io.MultiReader(bytes.NewReader(header), data)
	}
	dir, leaf := path.Split(gameRoot + "/" + f.Name)
	dir = strings.TrimSuffix(dir, "/")
	l, err := p.folder(ctx, dir, true)
	if err != nil {
		return err
	}
	key := strings.ToLower(leaf)
	if _, ok := l[key]; ok {
		return errors.New("Xbox files changed during transfer. Reconnect to check the game folder.")
	}
	q := remote(dir)
	q.Set("extract", "false")
	if err = p.post(ctx, filesAPI+"file", q, part{"file", leaf, data, f.Size}); err != nil {
		return fmt.Errorf("Sending %s: %w", leaf, err)
	}
	l, err = p.list(ctx, dir)
	if err != nil {
		return err
	}
	if e, ok := l[key]; !ok || e.dir() || e.FileSize != f.Size {
		return fmt.Errorf("Xbox did not confirm the size of %s. Check available storage.", leaf)
	}
	return nil
}
