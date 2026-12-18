package main

import (
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"
)

const localIP = "192.168.1.30"

type xbox struct {
	sync.Mutex
	files                                  map[string][]byte
	dirs                                   map[string]bool
	installed, runtime, busy, failed, auth bool
	uploads                                []string
	packages                               []string
	deployments                            int
	prior                                  []int
}

func (x *xbox) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	x.Lock()
	defer x.Unlock()
	if x.auth {
		user, pass, _ := r.BasicAuth()
		if user != "dev" || pass != "test" {
			w.WriteHeader(401)
			return
		}
	}
	if r.Method == "POST" {
		cookie, e := r.Cookie("CSRF-Token")
		if e != nil || cookie.Value != "random" || r.Header.Get("X-CSRF-Token") != "random" || r.ContentLength < 0 {
			w.WriteHeader(403)
			return
		}
	} else if r.Method != "GET" {
		w.WriteHeader(405)
		return
	}
	http.SetCookie(w, &http.Cookie{Name: "CSRF-Token", Value: "random", Path: "/", Secure: true})
	q := r.URL.Query()
	enc := json.NewEncoder(w)
	dir := strings.Trim(strings.ReplaceAll(q.Get("path"), "\\", "/"), "/")
	if strings.HasPrefix(r.URL.Path, filesAPI) && (q.Get("knownfolderid") != "DevelopmentFiles" || !strings.HasPrefix(q.Get("path"), "\\") || !x.dirs[dir]) {
		w.WriteHeader(404)
		return
	}
	switch r.Method + " " + r.URL.Path {
	case "GET " + packageAPI + "packages":
		packages := []string{}
		for _, n := range x.prior {
			packages = append(packages, strings.Replace(appID, ".22_", fmt.Sprintf(".%d_", n), 1))
		}
		if x.installed {
			packages = append(packages, appID)
		}
		if x.runtime {
			packages = append(packages, "Microsoft.VCLibs.140.00_14.0.33519.0_x64__8wekyb3d8bbwe")
		}
		data := []map[string]any{}
		for _, n := range packages {
			data = append(data, map[string]any{"PackageFullName": n, "RegisteredUsers": []string{"test"}})
		}
		enc.Encode(map[string]any{"InstalledPackages": data})
	case "GET /api/resourcemanager/processes":
		procs := []map[string]any{{"ImageName": "WWAHost.exe", "PackageFullName": "Microsoft.Xbox.DevHome_1_x64", "IsRunning": true}}
		if x.busy {
			procs = append(procs, map[string]any{"ImageName": "xeniacanary.exe", "IsRunning": true})
		}
		enc.Encode(map[string]any{"Processes": procs})
	case "GET " + filesAPI + "files":
		contents := []item{}
		for k := range x.dirs {
			if k != "" && path.Dir("/"+k) == "/"+dir {
				contents = append(contents, item{path.Base(k), 16, 0})
			}
		}
		for k, v := range x.files {
			if path.Dir("/"+k) == "/"+dir {
				contents = append(contents, item{path.Base(k), 32, int64(len(v))})
			}
		}
		enc.Encode(map[string]any{"Items": contents})
	case "POST " + filesAPI + "folder":
		name := q.Get("newfoldername")
		if name == "" || strings.ContainsAny(name, "/\\") {
			w.WriteHeader(400)
			return
		}
		x.dirs[path.Join(dir, name)] = true
	case "GET " + filesAPI + "file":
		if b, ok := x.files[path.Join(dir, q.Get("filename"))]; ok {
			w.Write(b)
		} else {
			w.WriteHeader(404)
		}
	case "POST " + filesAPI + "file":
		mr, e := r.MultipartReader()
		if e != nil || q.Get("extract") != "false" {
			w.WriteHeader(400)
			return
		}
		f, e := mr.NextPart()
		if e != nil || f.FormName() != "file" {
			w.WriteHeader(400)
			return
		}
		name := path.Join(dir, f.FileName())
		if _, ok := x.files[name]; ok {
			w.WriteHeader(409)
			return
		}
		data, e := io.ReadAll(f)
		if e != nil {
			w.WriteHeader(400)
			return
		}
		x.files[name] = data
		x.uploads = append(x.uploads, name)
		if _, err := mr.NextPart(); err != io.EOF {
			w.WriteHeader(400)
		}
	case "POST " + packageAPI + "package":
		if q.Get("package") != appName || x.busy {
			w.WriteHeader(400)
			return
		}
		mr, e := r.MultipartReader()
		if e != nil {
			w.WriteHeader(400)
			return
		}
		for {
			f, e := mr.NextPart()
			if e == io.EOF {
				break
			}
			if e != nil || f.FileName() != f.FormName() {
				w.WriteHeader(400)
				return
			}
			b, e := io.ReadAll(f)
			if e != nil || string(b) != map[string]string{appName: "APP", runtimeName: "LIB"}[f.FileName()] {
				w.WriteHeader(400)
				return
			}
			x.packages = append(x.packages, f.FileName())
		}
		x.deployments++
		x.installed = !x.failed
	case "GET " + packageAPI + "state":
		enc.Encode(map[string]any{"Success": !x.failed, "Code": 5})
	default:
		w.WriteHeader(404)
	}
}
func fixture(t *testing.T) (*xbox, *installer, start, [][]byte) {
	t.Helper()
	x := &xbox{files: map[string][]byte{}, dirs: map[string]bool{"": true}}
	fake := httptest.NewTLSServer(x)
	destination = func(string) string { return fake.Listener.Addr().String() }
	s := &installer{app: []byte("APP"), library: []byte("LIB"), secret: "token", address: "127.0.0.1:61234", quit: make(chan struct{}, 1)}
	t.Cleanup(func() { s.clear(); fake.Close(); destination = func(h string) string { return h } })
	pin, err := probe(context.Background(), localIP)
	if err != nil {
		t.Fatal(err)
	}
	xex := make([]byte, 96)
	for i, w := range []uint32{0x58455832, 1, 96, 0, 0, 1, 0x40006, 32, 0, 0, 0, 0x454108b1} {
		binary.BigEndian.PutUint32(xex[i*4:], w)
	}
	data := [][]byte{xex, []byte("hdr"), bytes.Repeat([]byte("sample"), 200000)}
	in := start{Address: localIP, Pin: pin}
	for i, name := range []string{"default.xex", "gen/main_xbox.hdr", "gen/test.ark"} {
		in.Files = append(in.Files, gameFile{name, int64(len(data[i]))})
	}
	return x, s, in, data
}
func sendTest(s *installer, route string, b []byte) error {
	r := httptest.NewRequest("POST", route, bytes.NewReader(b))
	_, err := s.call(r)
	return err
}
func TestInstall(t *testing.T) {
	x, s, in, data := fixture(t)
	x.auth = true
	ctx := context.Background()
	if _, e := s.begin(ctx, in); e == nil {
		t.Fatal("missing credentials")
	}
	in.User = "dev"
	in.Password = "test"
	todo, e := s.begin(ctx, in)
	if e != nil || fmt.Sprint(todo) != "[1 2 0]" {
		t.Fatal(e, todo)
	}
	if sendTest(s, "/finish", nil) == nil || sendTest(s, "/file?i=0", data[0]) == nil {
		t.Fatal("early install or out of order upload")
	}
	for n, i := range todo {
		if e = sendTest(s, "/file?i="+strconv.Itoa(i), data[i]); e != nil {
			t.Fatal(e)
		}
		if n == 0 {
			rest, err := s.begin(ctx, in)
			if err != nil || fmt.Sprint(rest) != "[2 0]" {
				t.Fatal(rest, err)
			}
		}
	}
	if e = sendTest(s, "/finish", nil); e != nil {
		t.Fatal(e)
	}
	if !x.installed || len(x.packages) != 2 || x.packages[1] != runtimeName || len(x.uploads) != 3 || x.uploads[2] != gameRoot+"/default.xex" {
		t.Fatal("incorrect deployment")
	}
	for i, f := range in.Files {
		if !bytes.Equal(data[i], x.files[gameRoot+"/"+f.Name]) {
			t.Fatal("transfer mismatch")
		}
	}
	in.Files = nil
	if _, e = s.begin(ctx, in); e != nil {
		t.Fatal(e)
	}
	if e = sendTest(s, "/finish", nil); e != nil || x.deployments != 1 {
		t.Fatal("repeat deployment", e)
	}
}
func TestSafeguards(t *testing.T) {
	x, s, in, _ := fixture(t)
	ctx := context.Background()
	for _, bad := range []string{"http://192.168.0.1", "localhost", "127.0.0.1", "https://8.8.8.8", "10.0.0.1:80", "https://bob@10.0.0.1", "10.0.0.1/path"} {
		if _, e := target(bad); e == nil {
			t.Fatal(bad)
		}
	}
	for _, bad := range []string{"../x", "gen/../x", "aux.txt", "x:stream", "/x", "x\\y", "gen/a\nx", "x.", "nested.zip"} {
		if safeName(bad) {
			t.Fatal(bad)
		}
	}
	bad := in
	bad.Pin = strings.Repeat("0", 64)
	if _, err := s.begin(ctx, bad); err == nil {
		t.Fatal("certificate changed")
	}
	x.busy = true
	if _, err := s.begin(ctx, in); err == nil {
		t.Fatal("running")
	}
	x.busy = false
	x.prior = []int{23}
	if _, err := s.begin(ctx, in); err == nil {
		t.Fatal("downgrade")
	}
	x.prior = []int{10}
	if _, err := s.begin(ctx, in); err == nil {
		t.Fatal("legacy")
	}
	x.prior = []int{10, 20}
	x.runtime = true
	x.files[gameRoot+"/gen/test.ark"] = []byte("old")
	for _, d := range []string{"Games", "Games/xbox360", gameRoot, gameRoot + "/gen"} {
		x.dirs[d] = true
	}
	if _, err := s.begin(ctx, in); err == nil {
		t.Fatal("overwrite")
	}
	if len(x.uploads) != 0 || x.deployments != 0 {
		t.Fatal("unexpected writes")
	}
	x.failed = true
	p := connect(localIP, in.Pin, "", "")
	if err := p.deploy(ctx, s.app, s.library); err == nil || len(x.packages) != 1 {
		t.Fatal("deployment failure missed or runtime duplicated", err)
	}
}
func TestBrowserProtection(t *testing.T) {
	_, s, _, _ := fixture(t)
	for _, a := range []struct {
		host, origin, key string
		code              int
	}{
		{s.address, "https://evil.invalid", s.secret, 403}, {s.address, "http://" + s.address, "", 403},
		{"elsewhere", "http://" + s.address, s.secret, 403}, {s.address, "http://" + s.address, s.secret, 200},
	} {
		req := httptest.NewRequest("POST", "/exit", nil)
		req.Host = a.host
		req.Header.Set("Origin", a.origin)
		req.Header.Set("X-Setup-Key", a.key)
		w := httptest.NewRecorder()
		s.ServeHTTP(w, req)
		if w.Code != a.code {
			t.Fatal(w.Code)
		}
	}
}

// Opt-in test harness. Excluded from the shipped executable.
func TestBrowserFixture(t *testing.T) {
	file := os.Getenv("SETUP_TEST_PAGE")
	if file == "" {
		t.Skip()
	}
	x, s, _, _ := fixture(t)
	var e error
	s.page, e = os.ReadFile(file)
	if e != nil {
		t.Fatal(e)
	}
	server := httptest.NewUnstartedServer(s)
	s.address = server.Listener.Addr().String()
	server.Start()
	defer server.Close()
	fmt.Println(server.URL + "/#" + s.secret)
	select {
	case <-s.quit:
	case <-time.After(2 * time.Minute):
		t.Fatal("timed out")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if !x.installed || len(x.uploads) != 3 || len(x.packages) != 2 {
		t.Fatal("incomplete browser flow")
	}
}
