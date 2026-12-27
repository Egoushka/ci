// readme-kit: one README system for every public repo. Draws the banner and the demo from `.github/readme.toml` and a
// real recording, checks the README against the system, and proves its quickstart in a clean container.
mod ansi;
mod check;
mod manifest;
mod svg;

use ansi::{Color, Span};
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode};

const USAGE: &str = "readme-kit <command> [--repo DIR]

  record     run [[demo.step]] commands in the repo, save .github/readme/demo.txt, then render
  render     write banner, demo and social SVGs under .github/readme/ from readme.toml and demo.txt
  check      exit 1 when the README or the generated files do not conform; prints what to change
  snippet    banner|demo: print the block the README carries
  quickstart print the ## Quickstart commands as one script
  prove      run that script in a clean container (docker, image from [quickstart]); a clone of this repo's
             GitHub URL reads the local checkout, so the proof is of the code beside the README";

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut repo = PathBuf::from(".");
    let mut rest = Vec::new();
    let mut it = args.into_iter();
    while let Some(a) = it.next() {
        if a == "--repo" {
            repo = PathBuf::from(it.next().unwrap_or_default());
        } else {
            rest.push(a);
        }
    }
    let r = match rest.first().map(String::as_str) {
        Some("record") => record(&repo).and_then(|_| render(&repo, true)),
        Some("render") => render(&repo, true),
        Some("check") => run_check(&repo),
        Some("snippet") => snippet(&repo, rest.get(1).map(String::as_str)),
        Some("quickstart") => quickstart(&repo).map(|s| print!("{s}")),
        Some("prove") => prove(&repo),
        _ => Err(USAGE.to_string()),
    };
    match r {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("{e}");
            ExitCode::FAILURE
        }
    }
}

fn out_dir(repo: &Path) -> PathBuf {
    repo.join(".github/readme")
}

fn record(repo: &Path) -> Result<(), String> {
    let m = manifest::load(repo)?;
    if m.demo_steps.is_empty() {
        return Err("readme.toml has no [[demo.step]] to record".into());
    }
    let mut text = String::new();
    for step in &m.demo_steps {
        let o = Command::new("bash")
            .arg("-c")
            .arg(format!("{} 2>&1", step.cmd))
            .current_dir(repo)
            .env("COLUMNS", m.demo_cols.to_string())
            .env("FORCE_COLOR", "1")
            .env("CLICOLOR_FORCE", "1")
            .env("TERM", "xterm-256color")
            .output()
            .map_err(|e| format!("{}: {e}", step.cmd))?;
        let out = String::from_utf8_lossy(&o.stdout).to_string();
        if !o.status.success() {
            return Err(format!("demo step failed ({}): {}\n{out}", o.status, step.cmd));
        }
        text.push_str(&format!("$ {}\n", step.cmd));
        let lines: Vec<&str> = out.trim_end_matches('\n').split('\n').collect();
        match step.show {
            Some((a, b)) => {
                if b > lines.len() {
                    return Err(format!("show = \"{a}-{b}\" for `{}`, but it printed {} lines", step.cmd, lines.len()));
                }
                if a > 1 {
                    text.push_str("\u{2026}\n");
                }
                for l in lines.iter().skip(a - 1).take(b + 1 - a) {
                    text.push_str(l);
                    text.push('\n');
                }
                if b < lines.len() {
                    text.push_str("\u{2026}\n");
                }
            }
            None => {
                for l in &lines {
                    text.push_str(l);
                    text.push('\n');
                }
            }
        }
    }
    std::fs::create_dir_all(out_dir(repo)).map_err(|e| e.to_string())?;
    std::fs::write(out_dir(repo).join("demo.txt"), text).map_err(|e| e.to_string())
}

/// Recorded lines with the prompt styled: `$` in the accent, the command bold, folds muted.
fn demo_lines(text: &str, cols: usize) -> Vec<Vec<Span>> {
    let mut out = Vec::new();
    for (raw, spans) in text.trim_end_matches('\n').split('\n').zip(ansi::parse(text.trim_end_matches('\n'))) {
        let line = if let Some(cmd) = raw.strip_prefix("$ ") {
            vec![
                Span { text: "$ ".into(), fg: Color::Accent, bold: true, dim: false },
                Span { text: cmd.into(), fg: Color::Default, bold: true, dim: false },
            ]
        } else if raw == "\u{2026}" || (raw.starts_with("== ") && raw.ends_with(" ==")) {
            vec![Span { text: raw.into(), fg: Color::Muted, bold: false, dim: false }]
        } else {
            spans
        };
        out.extend(ansi::wrap(line, cols));
    }
    out
}

fn files(repo: &Path) -> Result<Vec<(PathBuf, String)>, String> {
    let m = manifest::load(repo)?;
    let dir = out_dir(repo);
    let demo_txt = match &m.demo_transcript {
        Some((path, show)) => {
            let text = std::fs::read_to_string(repo.join(path)).map_err(|e| format!("demo.transcript {path}: {e}"))?;
            let lines: Vec<&str> = text.lines().collect();
            let (a, b) = show.unwrap_or((1, lines.len()));
            if b > lines.len() {
                return Err(format!("demo.show reaches line {b}, but {path} has {} lines", lines.len()));
            }
            Some(lines[a - 1..b].join("\n"))
        }
        None => std::fs::read_to_string(dir.join("demo.txt")).ok(),
    };
    if !m.demo_steps.is_empty() && demo_txt.is_none() {
        return Err(
            "readme.toml has [[demo.step]] but .github/readme/demo.txt is missing: run `readme-kit record`".into()
        );
    }
    let demo = demo_txt.as_deref().map(|t| demo_lines(t, m.demo_cols)).unwrap_or_default();
    // The banner quotes the manifest's specimen when it has one (so it need not repeat the demo below it), else the demo.
    let specimen: Vec<Vec<Span>> =
        if !m.specimen.is_empty() { demo_lines(&m.specimen.join("\n"), m.demo_cols) } else { demo.clone() };
    let mut out = Vec::new();
    for t in [&svg::LIGHT, &svg::DARK] {
        if m.welcome.is_none() {
            out.push((
                dir.join(format!("banner-{}.svg", t.name)),
                svg::banner(&m, &specimen, t, matches!(m.kind, manifest::Kind::Profile) && m.specimen.is_empty()),
            ));
        }
        if !demo.is_empty() {
            let title = m.demo_title.clone().unwrap_or_else(|| m.name.clone());
            out.push((dir.join(format!("demo-{}.svg", t.name)), svg::terminal(&title, &demo, t)));
        }
    }
    out.push((dir.join("social.svg"), social(&m, &specimen)));
    Ok(out)
}

/// 1280x640 card for the repository's social preview: the dark banner, then the promise in words.
fn social(m: &manifest::Manifest, specimen: &[Vec<Span>]) -> String {
    let banner = svg::banner(m, specimen, &svg::DARK, false);
    let inner = banner.trim_end().trim_end_matches("</svg>");
    let inner = &inner[inner.find('>').map(|i| i + 1).unwrap_or(0)..];
    let mut lines = vec![String::new()];
    for word in m.promise.split_whitespace() {
        // Wrap at the width the 40 px promise face fills, about 0.5 em per glyph across 1152 px.
        if lines.last().unwrap().chars().count() + word.len() + 1 > (1152.0 / (40.0 * 0.5)) as usize {
            lines.push(String::new());
        }
        let l = lines.last_mut().unwrap();
        if !l.is_empty() {
            l.push(' ');
        }
        l.push_str(word);
    }
    let mut s = format!(
        r##"<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="640" viewBox="0 0 1280 640"><rect width="1280" height="640" fill="#0b0c0e"/><g transform="translate(0 40)">{inner}</g>"##
    );
    let mut y = 440.0;
    for l in lines {
        s.push_str(&format!(
            r##"<text x="64" y="{y}" font-family="-apple-system, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif" font-size="40" fill="#f2f0eb">{}</text>"##,
            svg::esc(&l)
        ));
        y += 54.0;
    }
    s.push_str("</svg>\n");
    s
}

fn render(repo: &Path, write: bool) -> Result<(), String> {
    for (path, body) in files(repo)? {
        if write {
            std::fs::create_dir_all(path.parent().unwrap()).map_err(|e| e.to_string())?;
            std::fs::write(&path, body).map_err(|e| format!("{}: {e}", path.display()))?;
            println!("wrote {}", path.strip_prefix(repo).unwrap_or(&path).display());
        }
    }
    Ok(())
}

fn run_check(repo: &Path) -> Result<(), String> {
    let m = manifest::load(repo)?;
    let readme = std::fs::read_to_string(repo.join("README.md")).map_err(|e| format!("README.md: {e}"))?;
    let mut findings = check::check(&check::Doc::new(&readme), &m, repo);
    for (path, body) in files(repo)? {
        let rel = path.strip_prefix(repo).unwrap_or(&path).display().to_string();
        match std::fs::read_to_string(&path) {
            Ok(have) if have == body => {}
            Ok(_) => findings.push(check::Finding {
                rule: "generated",
                msg: format!("{rel} is stale or hand-edited: run `readme-kit render`"),
            }),
            Err(_) => findings
                .push(check::Finding { rule: "generated", msg: format!("{rel} is missing: run `readme-kit render`") }),
        }
    }
    if findings.is_empty() {
        println!("README conforms ({} {}).", m.kind.name(), m.name);
        return Ok(());
    }
    for x in &findings {
        println!("{:<10} {}", x.rule, x.msg);
    }
    Err(format!("{} finding(s): the README does not conform", findings.len()))
}

fn snippet(repo: &Path, which: Option<&str>) -> Result<(), String> {
    let m = manifest::load(repo)?;
    match which {
        Some("banner") => println!("{}", check::banner_html(&m)),
        Some("demo") => println!("{}", check::demo_html(&m).ok_or("readme.toml has no demo")?),
        _ => return Err("snippet banner|demo".into()),
    }
    Ok(())
}

fn quickstart(repo: &Path) -> Result<String, String> {
    let readme = std::fs::read_to_string(repo.join("README.md")).map_err(|e| format!("README.md: {e}"))?;
    Ok(check::quickstart_script(&check::Doc::new(&readme)))
}

fn prove(repo: &Path) -> Result<(), String> {
    let m = manifest::load(repo)?;
    let image = match (&m.quickstart_image, m.kind.runnable()) {
        (Some(i), _) => i.clone(),
        (None, false) => {
            println!("{} is a {}: it owes no quickstart, nothing to prove", m.name, m.kind.name());
            return Ok(());
        }
        (None, true) => return Err("readme.toml names no [quickstart] image".into()),
    };
    let script = quickstart(repo)?;
    // Mount the git top level, so a clone works when the README sits in a subdirectory (the ci fixture does).
    let top = Command::new("git")
        .args(["rev-parse", "--show-toplevel"])
        .current_dir(repo)
        .output()
        .ok()
        .filter(|o| o.status.success());
    let repo_abs = match top {
        Some(o) => PathBuf::from(String::from_utf8_lossy(&o.stdout).trim()),
        None => std::fs::canonicalize(repo).map_err(|e| e.to_string())?,
    };
    let url = format!("https://github.com/{}/{}", m.owner, m.name);
    // When the image has git, a clone of this repo's URL reads the mounted checkout instead of the network. insteadOf
    // matches prefixes and the longest wins: `{url}.git` goes to the checkout, and `{url}` followed by any character a
    // repo name may hold maps to itself, as does `{url}.git` followed by one, so a sibling
    // (`name-foo`, `name.github.io`) stays remote.
    let prelude = format!(
        "if command -v git >/dev/null; then git config --global --add safe.directory '*'; git config --global --add url.file:///src.insteadOf {url}; git config --global --add url.file:///src.insteadOf {url}.git; for c in {{a..z}} {{A..Z}} {{0..9}} . _ -; do for p in {url} {url}.git; do git config --global --add \"url.$p$c.insteadOf\" \"$p$c\"; done; done; fi\n"
    );
    let tmp = std::env::temp_dir().join(format!("readme-kit-{}", std::process::id()));
    std::fs::create_dir_all(&tmp).map_err(|e| e.to_string())?;
    // Writable by whatever user the image runs as: the script leaves a mark there when it reaches its last line.
    std::fs::set_permissions(&tmp, std::os::unix::fs::PermissionsExt::from_mode(0o777)).map_err(|e| e.to_string())?;
    let end = tmp.join("reached-end");
    let _ = std::fs::remove_file(&end);
    // The mark catches a script bash stopped reading early (a heredoc left open swallows the rest and still exits 0).
    std::fs::write(
        tmp.join("quickstart.sh"),
        format!("{prelude}cd \"$HOME\" 2>/dev/null || cd /tmp\n{script}: > /readme-kit/reached-end\n"),
    )
    .map_err(|e| e.to_string())?;
    println!("proving the quickstart of {} in a clean {image} container:\n{script}", m.name);
    let status = Command::new("docker")
        .args(["run", "--rm", "-v"])
        .arg(format!("{}:/src:ro", repo_abs.display()))
        .arg("-v")
        .arg(format!("{}:/readme-kit", tmp.display()))
        .args([&image, "bash", "/readme-kit/quickstart.sh"])
        .status()
        .map_err(|e| format!("docker: {e}"))?;
    let reached = end.exists();
    let _ = std::fs::remove_dir_all(&tmp);
    if status.success() && !reached {
        Err(format!(
            "the quickstart exited 0 in {image} but stopped before its last command: a heredoc or quote left open?"
        ))
    } else if status.success() {
        println!("quickstart exited 0 in {image}");
        Ok(())
    } else {
        Err(format!("quickstart failed in {image}: {status}"))
    }
}
