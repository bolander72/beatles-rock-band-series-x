package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"crypto/tls"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime/multipart"
	"net"
	"net/http"
	"net/http/cookiejar"
	"net/netip"
	"net/url"
	"strconv"
	"strings"
	"time"
)

const (
	appName     = "Beatles-Rock-Band-Launcher-0.6.0.22-x64.appx"
	runtimeName = "Microsoft.VCLibs.x64.14.00.appx"
	appID       = "XeniaRiffmasterLab_0.6.0.22_x64__d77wa0gxx6n9e"
	packageAPI  = "/api/app/packagemanager/"
	filesAPI    = "/api/filesystem/apps/"
)

type portal struct {
	host, user, password string
	client               *http.Client
}
type statusError int

func (s statusError) Error() string {
	switch s {
	case 401, 403:
		return "Access refused. Check the Device Portal username and password set in Dev Home, then reconnect."
	case 409:
		return "The Xbox is busy or the destination already exists. Close the game and check Device Portal."
	case 413:
		return "This Xbox rejected a large file. Use the manual transfer instructions."
	case 507:
		return "Xbox developer storage is full. Back up your data before making room."
	}
	return fmt.Sprintf("Device Portal returned HTTP %d. Check the console and available developer storage.", s)
}

func target(input string) (string, error) {
	input = strings.TrimSpace(input)
	if !strings.Contains(input, "://") {
		input = "https://" + input
	}
	u, e := url.Parse(input)
	invalid := errors.New("Enter the private IPv4 address from Dev Home, for example 192.168.1.30:11443.")
	if e != nil || u.Scheme != "https" || u.User != nil || u.RawQuery != "" || u.Fragment != "" || (u.Path != "" && u.Path != "/") {
		return "", invalid
	}
	ip, e := netip.ParseAddr(u.Hostname())
	if e != nil || !ip.Is4() || !ip.IsPrivate() || (u.Port() != "" && u.Port() != "11443") {
		return "", invalid
	}
	return ip.String() + ":11443", nil
}
func fingerprint(s tls.ConnectionState) string {
	sum := sha256.Sum256(s.PeerCertificates[0].Raw)
	return hex.EncodeToString(sum[:])
}

// Kept separate so tests can route both connections to a loopback TLS fixture.
var destination = func(host string) string { return host }

func probe(ctx context.Context, host string) (string, error) {
	// No credentials or application data are sent on first contact.
	d := tls.Dialer{NetDialer: &net.Dialer{Timeout: 6 * time.Second}, Config: &tls.Config{MinVersion: tls.VersionTLS12, InsecureSkipVerify: true}}
	c, err := d.DialContext(ctx, "tcp", destination(host))
	if err != nil {
		return "", errors.New("No response from Xbox. Check Dev Home, Remote access, the address and your Wi-Fi network.")
	}
	defer c.Close()
	return fingerprint(c.(*tls.Conn).ConnectionState()), nil
}
func connect(host, pin, user, password string) *portal {
	jar, _ := cookiejar.New(nil)
	t := &http.Transport{DialContext: (&net.Dialer{Timeout: 8 * time.Second}).DialContext, TLSHandshakeTimeout: 8 * time.Second, ResponseHeaderTimeout: 3 * time.Minute, IdleConnTimeout: 45 * time.Second,
		TLSClientConfig: &tls.Config{MinVersion: tls.VersionTLS12, InsecureSkipVerify: true,
			VerifyConnection: func(s tls.ConnectionState) error {
				if fingerprint(s) != pin {
					return errors.New("Xbox certificate changed. Check the console before reconnecting")
				}
				return nil
			}}}
	return &portal{host, user, password, &http.Client{Transport: t, Jar: jar, Timeout: 2 * time.Hour, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}
}
func (p *portal) request(ctx context.Context, method, path string, q url.Values, body io.Reader, size int64, ct string) (io.ReadCloser, error) {
	endpoint := "https://" + destination(p.host) + path
	if len(q) > 0 {
		endpoint += "?" + q.Encode()
	}
	req, err := http.NewRequestWithContext(ctx, method, endpoint, body)
	if err != nil {
		return nil, err
	}
	if p.user != "" {
		req.SetBasicAuth(p.user, p.password)
	}
	if method == "POST" {
		req.ContentLength = size
		if ct != "" {
			req.Header.Set("Content-Type", ct)
		}
		for _, c := range p.client.Jar.Cookies(req.URL) {
			if c.Name == "CSRF-Token" {
				req.Header.Set("X-CSRF-Token", c.Value)
			}
		}
		if req.Header.Get("X-CSRF-Token") == "" {
			return nil, errors.New("Missing Device Portal security token. Reconnect to the Xbox.")
		}
	}
	res, err := p.client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("Xbox connection failed. Check the address and reconnect. %w", err)
	}
	if res.StatusCode < 200 || res.StatusCode >= 300 {
		res.Body.Close()
		return nil, statusError(res.StatusCode)
	}
	return res.Body, nil
}
func (p *portal) get(ctx context.Context, path string, q url.Values, out any) error {
	body, err := p.request(ctx, "GET", path, q, nil, 0, "")
	if err != nil {
		return err
	}
	defer body.Close()
	dec := json.NewDecoder(io.LimitReader(body, 16<<20))
	if err = dec.Decode(out); err != nil && err != io.EOF {
		return errors.New("Invalid response. Confirm this is an Xbox Device Portal.")
	}
	return err
}

type part struct {
	name, filename string
	data           io.Reader
	size           int64
}

func (p *portal) post(ctx context.Context, path string, q url.Values, parts ...part) error {
	// Construct only the MIME boundaries in memory so a multi-GB file can
	// stream through with a known Content-Length on Device Portal.
	var readers []io.Reader
	var buf bytes.Buffer
	var total int64
	var ct string
	if len(parts) > 0 {
		w := multipart.NewWriter(&buf)
		ct = w.FormDataContentType()
		for _, f := range parts {
			if _, err := w.CreateFormFile(f.name, f.filename); err != nil {
				return err
			}
			total += int64(buf.Len()) + f.size
			readers = append(readers, bytes.NewReader(bytes.Clone(buf.Bytes())), io.LimitReader(f.data, f.size))
			buf.Reset()
		}
		if err := w.Close(); err != nil {
			return err
		}
		total += int64(buf.Len())
		readers = append(readers, bytes.NewReader(buf.Bytes()))
	}
	var stream io.Reader
	if len(readers) > 0 {
		stream = io.MultiReader(readers...)
	}
	body, err := p.request(ctx, "POST", path, q, stream, total, ct)
	if err != nil {
		return err
	}
	defer body.Close()
	_, err = io.Copy(io.Discard, io.LimitReader(body, 1<<20))
	return err
}
func (p *portal) idle(ctx context.Context) error {
	var data struct {
		Processes []struct {
			ImageName, PackageFullName, PackageFamilyName string
			IsRunning                                     bool
		}
	}
	if err := p.get(ctx, "/api/resourcemanager/processes", nil, &data); err != nil {
		return err
	}
	home := false
	for _, v := range data.Processes {
		id := strings.ToLower(v.ImageName + " " + v.PackageFullName + " " + v.PackageFamilyName)
		if strings.Contains(id, "devhome") && v.IsRunning {
			home = true
		}
		if strings.Contains(id, "xenia") && (v.IsRunning || !strings.EqualFold(v.ImageName, "RuntimeBroker.exe")) {
			return errors.New("Fully quit the game in Dev Home before installing. Your session has been left alone.")
		}
	}
	if !home {
		return errors.New("Open Dev Home on the Xbox and leave it on screen during installation.")
	}
	return nil
}

type inventory struct{ installed, runtime bool }

func (p *portal) packages(ctx context.Context) (inventory, error) {
	var data struct {
		InstalledPackages []struct {
			PackageFullName string
			RegisteredUsers []json.RawMessage
		}
	}
	var result inventory
	legacy, current := false, false
	if err := p.get(ctx, packageAPI+"packages", nil, &data); err != nil {
		return result, err
	}
	if data.InstalledPackages == nil {
		return result, errors.New("The Xbox did not return its package list.")
	}
	for _, pkg := range data.InstalledPackages {
		name := pkg.PackageFullName
		if name == appID && len(pkg.RegisteredUsers) > 0 {
			result.installed = true
		}
		if strings.HasPrefix(name, "XeniaRiffmasterLab_") && name != appID {
			fields := strings.Split(name, "_")
			if len(fields) != 5 || !strings.HasSuffix(name, "_x64__d77wa0gxx6n9e") || !strings.HasPrefix(fields[1], "0.6.0.") {
				return result, errors.New("Another launcher version is present. Installation stopped to protect it.")
			}
			v, err := strconv.Atoi(strings.TrimPrefix(fields[1], "0.6.0."))
			if err != nil || v > 22 || v < 0 {
				return result, errors.New("This installer won't downgrade the launcher or migrate legacy saves.")
			}
			if len(pkg.RegisteredUsers) > 0 {
				if v < 11 {
					legacy = true
				} else {
					current = true
				}
			}
		}
		if strings.HasPrefix(name, "Microsoft.VCLibs.140.00_") && strings.Contains(name, "_x64__") {
			var major, minor, build, rev int
			if n, _ := fmt.Sscanf(strings.Split(name, "_")[1], "%d.%d.%d.%d", &major, &minor, &build, &rev); n == 4 && (major > 14 || major == 14 && (minor > 0 || build >= 33519)) {
				result.runtime = true
			}
		}
	}
	// Xbox can retain a registration for a previous account alongside the active build.
	if legacy && !current && !result.installed {
		return result, errors.New("Back up and migrate legacy saves before updating a version 10 or older installation.")
	}
	return result, nil
}
func (p *portal) deploy(ctx context.Context, app, runtime []byte) error {
	inv, err := p.packages(ctx)
	if err != nil {
		return err
	}
	if err = p.idle(ctx); err != nil {
		return err
	}
	if inv.installed {
		return nil
	}
	parts := []part{{appName, appName, bytes.NewReader(app), int64(len(app))}}
	if !inv.runtime {
		parts = append(parts, part{runtimeName, runtimeName, bytes.NewReader(runtime), int64(len(runtime))})
	}
	if err = p.post(ctx, packageAPI+"package", url.Values{"package": {appName}}, parts...); err != nil {
		return fmt.Errorf("Installing launcher: %w", err)
	}
	timeout, cancel := context.WithTimeout(ctx, 3*time.Minute)
	defer cancel()
	for {
		if err := timeout.Err(); err != nil {
			return errors.New("Registration hasn't been confirmed. Check Dev Home before retrying.")
		}
		var state struct {
			Success *bool
			Code    json.RawMessage
		}
		err = p.get(timeout, packageAPI+"state", nil, &state)
		if err != nil && err != io.EOF {
			return err
		}
		if state.Success != nil && !*state.Success {
			return fmt.Errorf("Xbox declined the installation (code %.64s). Check Device Portal.", state.Code)
		}
		now, e := p.packages(timeout)
		if e != nil {
			return e
		}
		if now.installed {
			return nil
		}
		select {
		case <-timeout.Done():
		case <-time.After(2 * time.Second):
		}
	}
}
