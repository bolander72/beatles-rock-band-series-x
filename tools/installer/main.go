package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"sync"
	"time"
)

//go:embed assets/*
var assets embed.FS

type installer struct {
	mu                 sync.Mutex
	address, secret    string
	page, app, library []byte
	p                  *portal
	files              []gameFile
	pending            []int
	quit               chan struct{}
	last               time.Time
}
type start struct {
	Address, Pin, User, Password string
	Files                        []gameFile
}

func (s *installer) clear() {
	if s.p != nil {
		s.p.client.CloseIdleConnections()
		s.p = nil
	}
	s.files = nil
	s.pending = nil
}
func decode(r *http.Request, into any) error {
	if r.ContentLength < 0 || r.ContentLength > 16<<20 {
		return errors.New("Selection too large. Choose only the game.")
	}
	decoder := json.NewDecoder(r.Body)
	decoder.DisallowUnknownFields()
	if decoder.Decode(into) != nil {
		return errors.New("Invalid setup request. Reopen the installer.")
	}
	return nil
}
func (s *installer) begin(ctx context.Context, in start) ([]int, error) {
	s.clear()
	host, err := target(in.Address)
	if err != nil {
		return nil, err
	}
	if len(in.Pin) != 64 {
		return nil, errors.New("Check the Xbox address before installing.")
	}
	if err = validate(in.Files); err != nil {
		return nil, err
	}
	p := connect(host, in.Pin, in.User, in.Password)
	defer func() {
		if s.p != p {
			p.client.CloseIdleConnections()
		}
	}()
	if _, err = p.packages(ctx); err != nil {
		return nil, err
	}
	if err = p.idle(ctx); err != nil {
		return nil, err
	}
	todo, err := p.plan(ctx, in.Files)
	if err != nil {
		return nil, err
	}
	s.p = p
	s.files = in.Files
	s.pending = todo
	return todo, nil
}
func (s *installer) call(r *http.Request) (any, error) {
	ctx := r.Context()
	switch r.URL.Path {
	case "/probe":
		var in struct{ Address string }
		if e := decode(r, &in); e != nil {
			return nil, e
		}
		host, err := target(in.Address)
		if err != nil {
			return nil, err
		}
		pin, e := probe(ctx, host)
		if e != nil {
			return nil, e
		}
		return map[string]string{"pin": pin, "host": host}, nil
	case "/begin":
		var in start
		if err := decode(r, &in); err != nil {
			return nil, err
		}
		return s.begin(ctx, in)
	case "/exit":
		s.clear()
		select {
		case s.quit <- struct{}{}:
		default:
		}
		return true, nil
	}
	if s.p == nil {
		return nil, errors.New("Your connection expired. Connect again.")
	}
	switch r.URL.Path {
	case "/file":
		idx, err := strconv.Atoi(r.URL.Query().Get("i"))
		if err != nil || len(s.pending) == 0 || idx != s.pending[0] || r.ContentLength != s.files[idx].Size {
			return nil, errors.New("A file changed. Choose the game again.")
		}
		if err = s.p.put(ctx, s.files[idx], r.Body); err != nil {
			return nil, err
		}
		s.pending = s.pending[1:]
		return true, nil
	case "/finish":
		if len(s.pending) != 0 {
			return nil, errors.New("Complete the transfer before installing.")
		}
		remaining, err := s.p.plan(ctx, s.files)
		if err != nil {
			return nil, err
		}
		if len(remaining) > 0 {
			return nil, missing
		}
		if err = s.p.deploy(ctx, s.app, s.library); err != nil {
			return nil, err
		}
		s.clear()
		return true, nil
	}
	return nil, errors.New("Unknown operation.")
}

func (s *installer) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	h := w.Header()
	h.Set("Cache-Control", "no-store")
	h.Set("Referrer-Policy", "no-referrer")
	h.Set("X-Content-Type-Options", "nosniff")
	h.Set("Content-Security-Policy", "default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
	if r.Host != s.address {
		http.Error(w, "Invalid host", 403)
		return
	}
	if r.Method == "GET" && r.URL.Path == "/" {
		h.Set("Content-Type", "text/html; charset=utf-8")
		w.Write(s.page)
		return
	}
	if r.Method != "POST" || r.Header.Get("Origin") != "http://"+s.address || subtle.ConstantTimeCompare([]byte(r.Header.Get("X-Setup-Key")), []byte(s.secret)) != 1 {
		http.Error(w, "Open the desktop installer again.", 403)
		return
	}
	h.Set("Content-Type", "application/json")
	s.mu.Lock()
	defer s.mu.Unlock()
	defer func() { s.last = time.Now() }()
	value, err := s.call(r)
	if err != nil {
		if r.URL.Path != "/probe" {
			s.clear()
		}
		w.WriteHeader(400)
		json.NewEncoder(w).Encode(map[string]string{"error": err.Error()})
		return
	}
	json.NewEncoder(w).Encode(value)
}
func asset(name, sum string) []byte {
	var b []byte
	var err error
	if runtime.GOOS == "darwin" {
		// The universal Mac app shares one package across both CPU architectures.
		exe, e := os.Executable()
		if e != nil {
			panic(e)
		}
		b, err = os.ReadFile(filepath.Join(filepath.Dir(exe), "..", "Resources", name))
	} else {
		b, err = assets.ReadFile("assets/" + name)
	}
	if err != nil || fmt.Sprintf("%x", sha256.Sum256(b)) != sum {
		panic("Invalid installer package")
	}
	return b
}
func main() {
	app := asset(appName, "0b1b452c502cbb102fa5f1ab4ed0ecf33bea11b3e984214b8b619ebcb155bef5")
	lib := asset(runtimeName, "9c17b521f9d690a1f504da5108ed6eec5669eb3a8fd1331eef43e40d84e74283")
	page, err := assets.ReadFile("assets/index.html")
	if err != nil || bytes.Contains(page, []byte("/* GAME_READER */")) {
		panic("Missing setup page")
	}
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	secret := make([]byte, 32)
	if _, err = rand.Read(secret); err != nil {
		panic(err)
	}
	s := &installer{page: page, app: app, library: lib, address: l.Addr().String(), secret: hex.EncodeToString(secret), quit: make(chan struct{}, 1), last: time.Now()}
	srv := &http.Server{Handler: s, ReadHeaderTimeout: 5 * time.Second, IdleTimeout: 20 * time.Second, ReadTimeout: 2 * time.Hour, MaxHeaderBytes: 16384}
	go srv.Serve(l)
	address := "http://" + s.address + "/#" + s.secret
	var cmd *exec.Cmd
	switch runtime.GOOS {
	case "darwin":
		cmd = exec.Command("/usr/bin/open", address)
	case "windows":
		cmd = exec.Command("rundll32.exe", "url.dll,FileProtocolHandler", address)
	default:
		cmd = exec.Command("xdg-open", address)
	}
	if err := cmd.Start(); err != nil {
		fmt.Fprintln(os.Stderr, "Open this address on this computer:", address)
	} else {
		go cmd.Wait()
	}
	timer := time.NewTicker(30 * time.Second)
	for {
		select {
		case <-s.quit:
			ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
			defer cancel()
			srv.Shutdown(ctx)
			return
		case <-timer.C:
			if s.mu.TryLock() {
				inactive := time.Since(s.last) > 15*time.Minute
				s.mu.Unlock()
				if inactive {
					return
				}
			}
		}
	}
}
