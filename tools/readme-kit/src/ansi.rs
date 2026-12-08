// Recorded terminal output to coloured spans. Keeps SGR colour, bold and dim; drops every other escape (cursor moves,
// OSC titles and links), and folds carriage-return redraws to the last frame, as a terminal would show them.
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Color {
    Default,
    Ansi(u8),
    Accent,
    Muted,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Span {
    pub text: String,
    pub fg: Color,
    pub bold: bool,
    pub dim: bool,
}

#[derive(Clone, Copy)]
struct Style {
    fg: Color,
    bold: bool,
    dim: bool,
}

const PLAIN: Style = Style { fg: Color::Default, bold: false, dim: false };

fn sgr(st: &mut Style, params: &str) {
    let nums: Vec<u32> =
        if params.is_empty() { vec![0] } else { params.split(';').map(|p| p.parse().unwrap_or(0)).collect() };
    let mut i = 0;
    while i < nums.len() {
        match nums[i] {
            0 => *st = PLAIN,
            1 => st.bold = true,
            2 => st.dim = true,
            22 => {
                st.bold = false;
                st.dim = false
            }
            30..=37 => st.fg = Color::Ansi((nums[i] - 30) as u8),
            90..=97 => st.fg = Color::Ansi((nums[i] - 90) as u8),
            39 => st.fg = Color::Default,
            38 => {
                // 38;5;n and 38;2;r;g;b: the 16 base colours keep their slot, anything finer falls back to default.
                if nums.get(i + 1) == Some(&5) {
                    let n = nums.get(i + 2).copied().unwrap_or(0);
                    st.fg = if n < 16 { Color::Ansi((n % 8) as u8) } else { Color::Default };
                    i += 2;
                } else if nums.get(i + 1) == Some(&2) {
                    st.fg = Color::Default;
                    i += 4;
                }
            }
            _ => {}
        }
        i += 1;
    }
}

fn push(line: &mut Vec<Span>, st: Style, text: &str) {
    if text.is_empty() {
        return;
    }
    if let Some(last) = line.last_mut()
        && last.fg == st.fg
        && last.bold == st.bold
        && last.dim == st.dim
    {
        last.text.push_str(text);
        return;
    }
    line.push(Span { text: text.to_string(), fg: st.fg, bold: st.bold, dim: st.dim });
}

/// One input line (no '\n') to spans, styled from `st`, which carries across lines like a terminal's state.
fn line_spans(raw: &str, st: &mut Style) -> Vec<Span> {
    // A carriage return redraws the line: keep what follows the last one that has text after it.
    let raw = match raw.trim_end_matches('\r').rsplit_once('\r') {
        Some((_, tail)) => tail,
        None => raw.trim_end_matches('\r'),
    };
    let mut out = Vec::new();
    let mut buf = String::new();
    let mut chars = raw.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '\x1b' {
            match chars.peek() {
                Some('[') => {
                    chars.next();
                    let mut params = String::new();
                    let mut fin = ' ';
                    for d in chars.by_ref() {
                        if d.is_ascii_alphabetic() || d == '~' {
                            fin = d;
                            break;
                        }
                        params.push(d);
                    }
                    if fin == 'm' {
                        push(&mut out, *st, &buf);
                        buf.clear();
                        sgr(st, &params);
                    }
                }
                Some(']') => {
                    // OSC: up to BEL or ESC \.
                    chars.next();
                    while let Some(d) = chars.next() {
                        if d == '\x07' {
                            break;
                        }
                        if d == '\x1b' {
                            chars.next();
                            break;
                        }
                    }
                }
                _ => {
                    chars.next();
                }
            }
        } else if c == '\t' {
            let col: usize = out.iter().map(|s: &Span| s.text.chars().count()).sum::<usize>() + buf.chars().count();
            buf.push_str(&" ".repeat(8 - col % 8));
        } else if !c.is_control() {
            buf.push(c);
        }
    }
    push(&mut out, *st, &buf);
    out
}

pub fn parse(text: &str) -> Vec<Vec<Span>> {
    let mut st = PLAIN;
    text.split('\n').map(|l| line_spans(l, &mut st)).collect()
}

pub fn width(line: &[Span]) -> usize {
    line.iter().map(|s| s.text.chars().count()).sum()
}

/// Wrap a line at `cols` characters on word boundaries, continuation rows indented under the text of a list item
/// (`  - text`), so quoted output reads like prose rather than a terminal's hard cut. A word longer than a row is cut.
pub fn wrap(line: Vec<Span>, cols: usize) -> Vec<Vec<Span>> {
    if cols == 0 || width(&line) <= cols {
        return vec![line];
    }
    let chars: Vec<(char, usize)> =
        line.iter().enumerate().flat_map(|(i, s)| s.text.chars().map(move |c| (c, i))).collect();
    let lead = chars.iter().take_while(|(c, _)| *c == ' ').count();
    let rest: String = chars[lead..].iter().map(|(c, _)| *c).collect();
    let hang = lead + if rest.starts_with("- ") || rest.starts_with("* ") { 2 } else { 0 };
    let hang = if hang * 2 > cols { 0 } else { hang };
    let mut rows = Vec::new();
    let mut start = 0;
    let mut first = true;
    while start < chars.len() {
        let indent = if first { 0 } else { hang };
        let room = cols - indent;
        let mut end = (start + room).min(chars.len());
        if end < chars.len()
            && let Some(sp) = (start + 1..end).rev().find(|&k| chars[k].0 == ' ')
        {
            end = sp;
        }
        let mut row: Vec<Span> = Vec::new();
        if indent > 0 {
            row.push(Span { text: " ".repeat(indent), fg: Color::Default, bold: false, dim: false });
        }
        let pad = row.len();
        for &(c, si) in &chars[start..end] {
            let n = row.len();
            match row.last_mut() {
                Some(last)
                    if n > pad && last.fg == line[si].fg && last.bold == line[si].bold && last.dim == line[si].dim =>
                {
                    last.text.push(c)
                }
                _ => row.push(Span { text: c.to_string(), ..line[si].clone() }),
            }
        }
        rows.push(row);
        start = end;
        while start < chars.len() && chars[start].0 == ' ' {
            start += 1;
        }
        first = false;
    }
    rows
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn colours_bold_and_reset() {
        let l = parse("a\x1b[1;32mok\x1b[0m b");
        assert_eq!(l[0].len(), 3);
        assert_eq!(l[0][1], Span { text: "ok".into(), fg: Color::Ansi(2), bold: true, dim: false });
        assert_eq!(l[0][2].fg, Color::Default);
    }

    #[test]
    fn carriage_return_keeps_last_frame_and_osc_is_dropped() {
        let l = parse("10%\r55%\r100% done\x1b]8;;http://x\x07link\x1b]8;;\x07");
        assert_eq!(l[0][0].text, "100% donelink");
    }

    #[test]
    fn wrap_cuts_long_words_and_keeps_style() {
        let l = parse("\x1b[31mabcdef\x1b[0m");
        let rows = wrap(l[0].clone(), 4);
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[1][0].text, "ef");
        assert_eq!(rows[1][0].fg, Color::Ansi(1));
    }

    #[test]
    fn wrap_breaks_on_spaces_with_a_hanging_indent() {
        let l = parse(" - one two three four");
        let text: Vec<String> =
            wrap(l[0].clone(), 12).iter().map(|r| r.iter().map(|s| s.text.as_str()).collect()).collect();
        assert_eq!(text, vec![" - one two", "   three", "   four"]);
    }
}
