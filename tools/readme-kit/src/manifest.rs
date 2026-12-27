// The per-repo manifest, `.github/readme/readme.toml`. Everything the generator draws comes from here, so the banner, the
// promise line and the demo cannot drift from each other.
use std::path::Path;
use toml::{Table, Value};

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Kind {
    Tool,
    Library,
    List,
    Site,
    Profile,
    Lab,
}

impl Kind {
    fn parse(s: &str) -> Result<Kind, String> {
        Ok(match s {
            "tool" => Kind::Tool,
            "library" => Kind::Library,
            "list" => Kind::List,
            "site" => Kind::Site,
            "profile" => Kind::Profile,
            "lab" => Kind::Lab,
            _ => return Err(format!("kind = \"{s}\": expected tool, library, list, site, profile or lab")),
        })
    }
    pub fn name(self) -> &'static str {
        match self {
            Kind::Tool => "tool",
            Kind::Library => "library",
            Kind::List => "list",
            Kind::Site => "site",
            Kind::Profile => "profile",
            Kind::Lab => "lab",
        }
    }
    /// Kinds a stranger installs and runs: they owe a quickstart that runs in a clean container and a real demo.
    pub fn runnable(self) -> bool {
        matches!(self, Kind::Tool | Kind::Library)
    }
}

#[derive(Debug, Clone)]
pub struct Step {
    pub cmd: String,
    /// 1-based inclusive line range of the output to show; the rest is folded into one "…" line.
    pub show: Option<(usize, usize)>,
}

#[derive(Debug)]
pub struct Manifest {
    pub owner: String,
    pub name: String,
    pub promise: String,
    pub kind: Kind,
    pub tags: Vec<String>,
    pub demo_title: Option<String>,
    pub demo_steps: Vec<Step>,
    pub demo_image: Option<String>,
    /// A transcript kept in the repo (a real run that needs accounts the recorder lacks) and the lines to quote.
    pub demo_transcript: Option<(String, Option<(usize, usize)>)>,
    pub demo_cols: usize,
    pub quickstart_image: Option<String>,
    /// Lines drawn on the right of the banner when there is no recorded demo to quote (lists, sites).
    pub specimen: Vec<String>,
    /// Alt text of the repo's own welcome picture (`welcome.svg`, and `welcome-phone.svg` for narrow screens). It replaces
    /// the generated banner, so each README can open with a drawing made from what its program does.
    pub welcome: Option<String>,
}

fn str_of(t: &Table, k: &str) -> Option<String> {
    t.get(k).and_then(Value::as_str).map(str::to_string)
}

fn range(s: &str) -> Result<(usize, usize), String> {
    let bad = || format!("show = \"{s}\": expected FROM-TO, 1-based, FROM <= TO");
    let (a, b) = s.split_once('-').ok_or_else(bad)?;
    let a: usize = a.trim().parse().map_err(|_| bad())?;
    let b: usize = b.trim().parse().map_err(|_| bad())?;
    if a == 0 || b < a {
        return Err(bad());
    }
    Ok((a, b))
}

pub fn parse(text: &str, origin: &str) -> Result<Manifest, String> {
    let t: Table = text.parse().map_err(|e| format!("{origin}: {e}"))?;
    let need = |k: &str| str_of(&t, k).ok_or(format!("{origin}: `{k}` is required"));
    let demo = t.get("demo").and_then(Value::as_table);
    let mut steps = Vec::new();
    if let Some(arr) = demo.and_then(|d| d.get("step")).and_then(Value::as_array) {
        for s in arr {
            let s = s.as_table().ok_or("[[demo.step]] must be a table")?;
            steps.push(Step {
                cmd: str_of(s, "cmd").ok_or("[[demo.step]] needs cmd")?,
                show: str_of(s, "show").map(|r| range(&r)).transpose()?,
            });
        }
    }
    let strings = |v: Option<&Value>| -> Vec<String> {
        v.and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default()
    };
    // These reach a `docker run` argument list and a git URL from a pull request's checkout: plain names only.
    let plain = |k: &str, v: &str, extra: &str| -> Result<(), String> {
        if v.is_empty()
            || v.starts_with('-')
            || !v.chars().all(|c| c.is_ascii_alphanumeric() || "._-".contains(c) || extra.contains(c))
        {
            return Err(format!(
                "{origin}: `{k}` = \"{v}\": letters, digits and {}only, not starting with -",
                if extra.is_empty() { "._- " } else { "._-/:@ " }
            ));
        }
        Ok(())
    };
    let promise = need("promise")?;
    if promise.contains('\n') {
        return Err(format!("{origin}: `promise` is one line"));
    }
    let owner = str_of(&t, "owner").unwrap_or_else(|| "Egoushka".into());
    let name = need("name")?;
    plain("owner", &owner, "")?;
    plain("name", &name, "")?;
    let quickstart_image = t.get("quickstart").and_then(Value::as_table).and_then(|q| str_of(q, "image"));
    if let Some(i) = &quickstart_image {
        plain("quickstart.image", i, "/:@")?;
    }
    let demo_cols = match demo.and_then(|d| d.get("cols")) {
        None => 100,
        Some(v) => match v.as_integer() {
            Some(c) if c >= 1 => c as usize,
            _ => return Err(format!("{origin}: demo.cols is a whole number of columns, 1 or more")),
        },
    };
    let welcome = str_of(&t, "welcome");
    if welcome.as_deref().is_some_and(|w| w.trim().is_empty() || w.contains('\n')) {
        return Err(format!("{origin}: `welcome` is one line that says what the picture shows"));
    }
    Ok(Manifest {
        owner,
        name,
        promise,
        kind: Kind::parse(&need("kind")?)?,
        tags: strings(t.get("tags")),
        demo_title: demo.and_then(|d| str_of(d, "title")),
        demo_steps: steps,
        demo_image: demo.and_then(|d| str_of(d, "image")),
        demo_transcript: match demo.and_then(|d| str_of(d, "transcript")) {
            Some(path) => Some((path, demo.and_then(|d| str_of(d, "show")).map(|r| range(&r)).transpose()?)),
            None => None,
        },
        demo_cols,
        quickstart_image,
        specimen: strings(t.get("specimen")),
        welcome,
    })
}

pub fn load(repo: &Path) -> Result<Manifest, String> {
    // `.github/readme.*` is what GitHub takes for the README (a profile showed the toml instead of README.md), so the
    // manifest lives in `.github/readme/`; the old place still loads so repos move when they next touch it.
    let moved = repo.join(".github/readme/readme.toml");
    let path = if moved.exists() { moved } else { repo.join(".github/readme.toml") };
    let text = std::fs::read_to_string(&path).map_err(|e| format!("{}: {e}", path.display()))?;
    parse(&text, &path.display().to_string())
}

#[cfg(test)]
mod tests {
    use super::parse;

    fn err(extra: &str) -> String {
        parse(&format!("name = \"x\"\npromise = \"p\"\nkind = \"tool\"\n{extra}"), "t").unwrap_err()
    }

    #[test]
    fn names_and_image_are_plain() {
        assert!(err("owner = \"a b\"").contains("owner"));
        assert!(err("[quickstart]\nimage = \"--privileged\"").contains("quickstart.image"));
        assert!(err("[quickstart]\nimage = \"debian; rm\"").contains("quickstart.image"));
        assert!(parse("name = \"x\"\npromise = \"p\"\nkind = \"tool\"\n[quickstart]\nimage = \"mcr.microsoft.com/dotnet/sdk:10.0\"", "t").is_ok());
    }

    #[test]
    fn welcome_is_one_line_of_words() {
        assert!(err("welcome = \" \"").contains("welcome"));
        assert!(err("welcome = \"a\\nb\"").contains("welcome"));
    }

    #[test]
    fn cols_and_show_are_checked() {
        assert!(err("[demo]\ncols = 0").contains("cols"));
        assert!(err("[demo]\ntranscript = \"d\"\nshow = \"5-2\"").contains("show"));
    }

    #[test]
    fn loads_the_manifest_from_either_place() {
        let body = "name = \"x\"\npromise = \"p\"\nkind = \"tool\"\n";
        let d = std::env::temp_dir().join(format!("readme-kit-manifest-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(d.join(".github/readme")).unwrap();
        std::fs::write(d.join(".github/readme.toml"), body.replace("\"x\"", "\"old\"")).unwrap();
        assert_eq!(super::load(&d).unwrap().name, "old");
        std::fs::write(d.join(".github/readme/readme.toml"), body).unwrap();
        assert_eq!(super::load(&d).unwrap().name, "x");
        let _ = std::fs::remove_dir_all(&d);
    }
}
