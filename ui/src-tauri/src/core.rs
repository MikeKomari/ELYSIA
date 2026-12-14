//! Starts the ELYSIA core (Python) as a child process, reads its page link, and stops it on quit.
//!
//! The core prints one line `ELYSIA_APP {"url": "http://127.0.0.1:<port>/index.html?ws=..&token=.."}`.
//! Everything else it prints is drained and dropped (the core keeps its own log files).
//! Quitting closes the core's stdin: it ends its conversation and exits; after 4 s it is killed.

use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::mpsc;
use std::time::{Duration, Instant};

pub struct Core {
    child: Child,
}

#[derive(Debug)]
pub enum StartError {
    NoRepo,
    NoPython(PathBuf),
    Spawn(std::io::Error),
    Exited,
    Timeout,
}

impl std::fmt::Display for StartError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            StartError::NoRepo => write!(f, "Can't find the ELYSIA folder. Set ELYSIA_REPO to it, or keep the app inside it."),
            StartError::NoPython(p) => write!(f, "ELYSIA isn't set up yet ({} is missing). Run setup.cmd first.", p.display()),
            StartError::Spawn(e) => write!(f, "Couldn't start the core: {e}"),
            StartError::Exited => write!(f, "The core stopped while starting. See the log in %LOCALAPPDATA%\\ELYSIA\\logs."),
            StartError::Timeout => write!(f, "The core took too long to start. See the log in %LOCALAPPDATA%\\ELYSIA\\logs."),
        }
    }
}

/// The repo folder: ELYSIA_REPO, else the first parent of the app (or of the working folder) holding the core.
pub fn find_repo() -> Option<PathBuf> {
    let is_repo = |p: &Path| p.join("core").join("elysia").join("__main__.py").is_file();
    if let Ok(dir) = std::env::var("ELYSIA_REPO") {
        let p = PathBuf::from(dir);
        return is_repo(&p).then_some(p);
    }
    let starts = [std::env::current_exe().ok(), std::env::current_dir().ok()];
    starts.into_iter().flatten().find_map(|start| start.ancestors().find(|p| is_repo(p)).map(Path::to_path_buf))
}

fn python(repo: &Path) -> PathBuf {
    let venv = repo.join("core").join(".venv");
    if cfg!(windows) { venv.join("Scripts").join("python.exe") } else { venv.join("bin").join("python") }
}

/// Parse the one line the core prints for us. Only an http://127.0.0.1 link is accepted.
pub fn parse_link(line: &str) -> Option<String> {
    let json = line.trim().strip_prefix("ELYSIA_APP ")?;
    let v: serde_json::Value = serde_json::from_str(json).ok()?;
    let url = v.get("url")?.as_str()?;
    url.starts_with("http://127.0.0.1:").then(|| url.to_string())
}

impl Core {
    pub fn start(timeout: Duration) -> Result<(Core, String), StartError> {
        let repo = find_repo().ok_or(StartError::NoRepo)?;
        let py = python(&repo);
        if !py.is_file() {
            return Err(StartError::NoPython(py));
        }
        let mut cmd = Command::new(&py);
        cmd.args(["-m", "elysia", "--app"])
            .current_dir(repo.join("core"))
            .env("NO_COLOR", "1")
            .env("PYTHONUNBUFFERED", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW); // no console window flashing up
        }
        let mut child = cmd.spawn().map_err(StartError::Spawn)?;
        let stdout = child.stdout.take().expect("piped stdout");
        let (tx, rx) = mpsc::channel();
        std::thread::spawn(move || {
            let mut sent = false;
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                if !sent {
                    if let Some(url) = parse_link(&line) {
                        let _ = tx.send(url);
                        sent = true;
                    }
                }
                // keep draining so the core never blocks on a full pipe
            }
        });
        let deadline = Instant::now() + timeout;
        loop {
            match rx.recv_timeout(Duration::from_millis(200)) {
                Ok(url) => return Ok((Core { child }, url)),
                Err(mpsc::RecvTimeoutError::Disconnected) => {
                    let _ = child.kill();
                    return Err(StartError::Exited);
                }
                Err(mpsc::RecvTimeoutError::Timeout) => {
                    if let Ok(Some(_)) = child.try_wait() {
                        return Err(StartError::Exited);
                    }
                    if Instant::now() > deadline {
                        let _ = child.kill();
                        return Err(StartError::Timeout);
                    }
                }
            }
        }
    }

    pub fn running(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }

    /// Close stdin (the core then shuts down cleanly); kill it if it is still running after `grace`.
    pub fn stop(mut self, grace: Duration) {
        drop(self.child.stdin.take());
        let deadline = Instant::now() + grace;
        while Instant::now() < deadline {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn link_must_be_local_http() {
        assert_eq!(
            parse_link(r#"ELYSIA_APP {"url": "http://127.0.0.1:5000/index.html?ws=5000&token=x"}"#).as_deref(),
            Some("http://127.0.0.1:5000/index.html?ws=5000&token=x")
        );
        assert_eq!(parse_link(r#"ELYSIA_APP {"url": "https://evil.example/"}"#), None);
        assert_eq!(parse_link("ELYSIA says hi"), None);
        assert_eq!(parse_link("ELYSIA_APP not json"), None);
    }
}
