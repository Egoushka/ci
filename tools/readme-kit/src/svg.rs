// The drawn parts of the README system: the banner and the terminal demo, each in a light and a dark set that share
// one layout. GitHub serves SVG through an <img>, so no web fonts load: faces are system stacks, and widths are
// estimated from average glyph advances rather than measured.
use crate::ansi::{Color, Span};
use crate::manifest::Manifest;

pub struct Theme {
    pub name: &'static str,
    bg: &'static str,
    ink: &'static str,
    muted: &'static str,
    rule: &'static str,
    accent: &'static str,
    term_bg: &'static str,
    // Terminal colours, indexed as ANSI 0-7; the bright half reuses them.
    ansi: [&'static str; 8],
}

// Paper and graphite, with the amber of hrabovskyi.online as the one accent. Contrast of text on its ground (WCAG):
// light ink 16.9:1, muted 5.6:1, accent 4.6:1; dark ink 16.4:1, muted 6.4:1, accent 9.0:1.
pub const LIGHT: Theme = Theme {
    name: "light",
    bg: "#fbfaf7",
    ink: "#1a1814",
    muted: "#5f5a51",
    rule: "#e4dfd5",
    accent: "#9a5b00",
    term_bg: "#f4f1ea",
    ansi: ["#1a1814", "#b3261e", "#2e7d32", "#8a5300", "#1f5fbf", "#7b3fb5", "#0e7c80", "#5f5a51"],
};
pub const DARK: Theme = Theme {
    name: "dark",
    bg: "#111215",
    ink: "#f2f0eb",
    muted: "#a19c92",
    rule: "#2a2c31",
    accent: "#f2a03d",
    term_bg: "#17181c",
    ansi: ["#a19c92", "#f07167", "#7bc47f", "#f2a03d", "#7aa2f7", "#c49bf5", "#6cc6c9", "#e6e3dc"],
};

const SANS: &str = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif";
const MONO: &str = "ui-monospace, 'SF Mono', Menlo, 'Cascadia Mono', 'DejaVu Sans Mono', Consolas, monospace";
// Average advance of a monospace glyph, in em. Every stack above sits within a few percent of it.
const MONO_EM: f64 = 0.602;
// Average advance of a bold sans glyph in a lowercase name, in em; used only to shrink long names to fit.
const SANS_BOLD_EM: f64 = 0.6;

pub fn esc(s: &str) -> String {
    s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;").replace('"', "&quot;")
}

fn fmt(v: f64) -> String {
    let s = format!("{v:.1}");
    s.strip_suffix(".0").map(str::to_string).unwrap_or(s)
}

/// Banner: 1280x320. Left: owner/name label, the name large, the tags. Right: a specimen of the real thing (the first
/// lines of the recorded demo, or the manifest's `specimen`), fading out, so each banner is drawn from its own product.
pub fn banner(m: &Manifest, specimen: &[Vec<Span>], t: &Theme, compact: bool) -> String {
    // A profile banner with no specimen is a slim strip (name, label, tags): it should sit in GitHub's page, not fill it.
    let (w, h) = (1280.0, if compact { 190.0 } else { 320.0 });
    let label_y = if compact { 54.0 } else { 86.0 };
    let pad = 64.0;
    let left_w = if specimen.is_empty() { w - 2.0 * pad } else { 600.0 };
    let name_size = (left_w / (m.name.chars().count() as f64 * SANS_BOLD_EM)).min(if compact { 60.0 } else { 104.0 });
    let mut s = String::new();
    s.push_str(&format!(
        r#"<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{}">"#,
        esc(&format!("{}: {}", m.name, m.promise))
    ));
    s.push_str(&format!(
        r#"<defs><clipPath id="c"><rect width="{w}" height="{h}" rx="14"/></clipPath><linearGradient id="f" x1="0" x2="1"><stop offset="0" stop-color="{bg}" stop-opacity="0"/><stop offset="1" stop-color="{bg}"/></linearGradient><linearGradient id="fb" x1="0" x2="0" y1="0" y2="1"><stop offset="0.55" stop-color="{bg}" stop-opacity="0"/><stop offset="1" stop-color="{bg}"/></linearGradient></defs>"#,
        bg = t.bg
    ));
    s.push_str(&format!(r#"<g clip-path="url(#c)"><rect width="{w}" height="{h}" fill="{}"/>"#, t.bg));
    s.push_str(&format!(
        r#"<rect x="0.5" y="0.5" width="{}" height="{}" rx="14" fill="none" stroke="{}"/>"#,
        w - 1.0,
        h - 1.0,
        t.rule
    ));
    // The accent: one bar at the left edge, the same in every repo.
    s.push_str(&format!(r#"<rect x="0" y="0" width="8" height="{h}" fill="{}"/>"#, t.accent));

    if !specimen.is_empty() {
        let x0 = 700.0;
        s.push_str(&format!(r#"<line x1="{x0}" y1="0" x2="{x0}" y2="{h}" stroke="{}"/>"#, t.rule));
        let size = 17.0;
        let lh = 27.0;
        let mut y = 62.0;
        for line in specimen.iter().take(((h - 40.0) / lh) as usize) {
            s.push_str(&format!(
                r#"<text x="{}" y="{}" font-family="{MONO}" font-size="{size}" xml:space="preserve">"#,
                x0 + 36.0,
                fmt(y)
            ));
            s.push_str(&tspans(line, t, t.muted));
            s.push_str("</text>");
            y += lh;
        }
        s.push_str(&format!(r#"<rect x="{}" y="0" width="{}" height="{h}" fill="url(#f)"/>"#, w - 220.0, 220.0));
        s.push_str(&format!(r#"<rect x="{x0}" y="0" width="{}" height="{h}" fill="url(#fb)"/>"#, w - x0));
    }

    let label = format!("{}/{}", m.owner.to_lowercase(), m.name);
    s.push_str(&format!(
        r#"<text x="{pad}" y="{label_y}" font-family="{MONO}" font-size="20" fill="{}">{}</text>"#,
        t.muted,
        esc(&label)
    ));
    s.push_str(&format!(
        r#"<text x="{pad}" y="{}" font-family="{SANS}" font-size="{}" font-weight="700" letter-spacing="{}" fill="{}">{}</text>"#,
        fmt(label_y + if compact { 22.0 } else { 28.0 } + name_size * 0.92),
        fmt(name_size),
        fmt(-name_size * 0.03),
        t.ink,
        esc(&m.name)
    ));
    if !m.tags.is_empty() {
        s.push_str(&format!(
            r#"<text x="{pad}" y="{}" font-family="{MONO}" font-size="20" fill="{}">"#,
            h - if compact { 30.0 } else { 58.0 },
            t.muted
        ));
        for (i, tag) in m.tags.iter().enumerate() {
            if i > 0 {
                s.push_str(&format!(r#"<tspan fill="{}"> · </tspan>"#, t.rule));
            }
            s.push_str(&esc(tag));
        }
        s.push_str("</text>");
    }
    s.push_str("</g></svg>\n");
    s
}

fn color(c: Color, t: &Theme, default: &str) -> String {
    match c {
        Color::Default => default.to_string(),
        Color::Ansi(i) => t.ansi[(i % 8) as usize].to_string(),
        Color::Accent => t.accent.to_string(),
        Color::Muted => t.muted.to_string(),
    }
}

fn tspans(line: &[Span], t: &Theme, default: &str) -> String {
    let mut s = String::new();
    for sp in line {
        let mut attrs = format!(r#" fill="{}""#, color(sp.fg, t, default));
        if sp.bold {
            attrs.push_str(r#" font-weight="700""#);
        }
        if sp.dim {
            attrs.push_str(r#" opacity="0.7""#);
        }
        s.push_str(&format!("<tspan{attrs}>{}</tspan>", esc(&sp.text)));
    }
    s
}

/// Terminal card: a title strip and the recorded lines, sized to the longest line.
pub fn terminal(title: &str, lines: &[Vec<Span>], t: &Theme) -> String {
    let size = 14.0;
    let lh = 21.0;
    let pad = 24.0;
    let cols = lines.iter().map(|l| l.iter().map(|s| s.text.chars().count()).sum::<usize>()).max().unwrap_or(0);
    let w = (cols as f64 * size * MONO_EM + 2.0 * pad).max(560.0).ceil();
    let top = 44.0;
    let h = (top + pad * 0.75 + lines.len() as f64 * lh + pad).ceil();
    let mut s = String::new();
    s.push_str(&format!(
        r#"<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{}">"#,
        esc(&format!("Terminal recording: {title}"))
    ));
    s.push_str(&format!(
        r#"<rect x="0.5" y="0.5" width="{}" height="{}" rx="12" fill="{}" stroke="{}"/>"#,
        w - 1.0,
        h - 1.0,
        t.term_bg,
        t.rule
    ));
    s.push_str(&format!(r#"<line x1="0" y1="{top}" x2="{w}" y2="{top}" stroke="{}"/>"#, t.rule));
    s.push_str(&format!(
        r#"<rect x="{pad}" y="{}" width="8" height="8" rx="1" fill="{}"/>"#,
        top / 2.0 - 4.0,
        t.accent
    ));
    s.push_str(&format!(
        r#"<text x="{}" y="{}" font-family="{MONO}" font-size="13" fill="{}">{}</text>"#,
        pad + 18.0,
        fmt(top / 2.0 + 4.5),
        t.muted,
        esc(title)
    ));
    let mut y = top + pad * 0.75 + lh * 0.75;
    for line in lines {
        s.push_str(&format!(
            r#"<text x="{pad}" y="{}" font-family="{MONO}" font-size="{size}" xml:space="preserve">"#,
            fmt(y)
        ));
        s.push_str(&tspans(line, t, t.ink));
        s.push_str("</text>");
        y += lh;
    }
    s.push_str("</svg>\n");
    s
}
