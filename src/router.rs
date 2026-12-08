//! Small, local lexical-vector fallback for slot-free, read-only diagnostics.
//! This is not a neural embedding model. Scores are similarity, not probability.
use crate::intent::{Action, Intent};
use std::{collections::HashMap, sync::OnceLock};

const MIN_SCORE: f32 = 0.70;
const MIN_MARGIN: f32 = 0.12;
type Features = HashMap<String, f32>;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Goal {
    Battery,
    Memory,
    MemoryTop,
    CpuTop,
    Disk,
    Uptime,
    System,
    Diagnostic,
}

const EXAMPLES: &[(Goal, &[&str])] = &[
    (Goal::Battery, &[
        "сколько заряда осталось", "сколько зарядки на маке",
        "какой процент батареи", "покажи остаток заряда батареи",
        "how much charge is left", "what percentage is my battery",
        "show remaining battery charge",
    ]),
    (Goal::Memory, &[
        "сколько оперативной памяти занято", "покажи состояние оперативной памяти",
        "сколько свободной оперативки", "какой объем доступной памяти",
        "how much ram is available", "how much memory is in use",
        "show current memory usage",
    ]),
    (Goal::MemoryTop, &[
        "какие приложения жрут память", "кто сжирает больше всего оперативки",
        "что отъедает оперативную память", "какие программы потребляют больше всего озу",
        "which apps are eating my ram", "which applications consume the most memory",
        "what is hogging my ram",
    ]),
    (Goal::CpuTop, &[
        "какие приложения грузят процессор", "что жрет больше всего cpu",
        "кто нагружает процессор", "какие программы съедают ресурсы процессора",
        "which apps are hogging the cpu", "what is using the most cpu",
        "which programs are taxing the processor",
    ]),
    (Goal::Disk, &[
        "сколько места осталось на диске", "сколько свободного места на маке",
        "какой остаток свободного места", "покажи сколько дискового пространства свободно",
        "how much storage is left on my mac", "how much disk space is available",
        "show remaining disk space",
    ]),
    (Goal::Uptime, &[
        "сколько времени мак работает без перезагрузки", "как давно включен компьютер",
        "сколько времени прошло с запуска системы", "how long has my mac been running",
        "when did my computer last reboot", "show how long my computer has been on",
    ]),
    (Goal::System, &[
        "какая версия макос установлена", "покажи сведения о моем маке",
        "какая операционная система установлена", "what version of macos am i running",
        "show details about my mac", "what operating system is installed",
    ]),
    (Goal::Diagnostic, &[
        "почему мой мак так сильно лагает", "почему компьютер стал медленным",
        "почему макбук зависает", "отчего компьютер работает медленно",
        "why is my mac so sluggish", "why has my computer become slow",
        "why is my mac lagging",
    ]),
];

fn features(text: &str) -> Features {
    let normalized = text.to_lowercase().replace('ё', "е");
    let mut result = Features::new();
    for token in normalized.split(|c: char| !c.is_alphanumeric()).filter(|s| !s.is_empty()) {
        result.insert(format!("w:{token}"), 2.0);
        let chars: Vec<char> = format!("^{token}$").chars().collect();
        for window in chars.windows(3) {
            let gram: String = window.iter().collect();
            result.insert(format!("g:{gram}"), 1.0);
        }
    }
    let norm = result.values().map(|weight| weight * weight).sum::<f32>().sqrt();
    if norm > 0.0 {
        for weight in result.values_mut() {
            *weight /= norm;
        }
    }
    result
}

fn similarity(a: &Features, b: &Features) -> f32 {
    a.iter().map(|(key, value)| value * b.get(key).copied().unwrap_or(0.0)).sum()
}

fn eligible(text: &str) -> bool {
    if text.len() > 320 || text.contains(['/', '\\', '.', ':', ';', '\n', '\r', '|', '&', '$', '`', '<', '>', '"', '\'']) {
        return false;
    }
    let lower = text.to_lowercase();
    let words: Vec<_> = lower.split(|c: char| !c.is_alphanumeric()).filter(|s| !s.is_empty()).collect();
    if !(3..=15).contains(&words.len()) {
        return false;
    }
    if !matches!(words[0], "сколько" | "какой" | "какая" | "какие" | "кто" | "что" | "почему" | "отчего" | "покажи" | "как" | "how" | "what" | "which" | "why" | "when" | "show") {
        return false;
    }
    !words.iter().any(|word| {
        word.chars().any(|c| c.is_numeric())
            || matches!(*word, "не" | "ни" | "нет" | "not" | "never" | "no" | "dont" | "and" | "then" | "или" | "or" | "и")
            || matches!(crate::lexicon::verb(word), Some(crate::lexicon::Verb::Delete | crate::lexicon::Verb::Kill | crate::lexicon::Verb::Move | crate::lexicon::Verb::Clear | crate::lexicon::Verb::Create | crate::lexicon::Verb::Copy | crate::lexicon::Verb::Rename))
    })
}

pub fn route(text: &str) -> Option<Intent> {
    if !eligible(text) {
        return None;
    }
    static INDEX: OnceLock<Vec<(Goal, Vec<Features>)>> = OnceLock::new();
    let index = INDEX.get_or_init(|| EXAMPLES.iter().map(|(goal, examples)| {
        (*goal, examples.iter().map(|example| features(example)).collect())
    }).collect());
    let query = features(text);
    let mut scores: Vec<_> = index.iter().map(|(goal, examples)| {
        let score = examples.iter().map(|example| similarity(&query, example)).fold(0.0_f32, f32::max);
        (*goal, score)
    }).collect();
    scores.sort_by(|a, b| b.1.total_cmp(&a.1));
    let [(goal, best), (_, runner_up), ..] = scores.as_slice() else { return None };
    if *best < MIN_SCORE || best - runner_up < MIN_MARGIN {
        return None;
    }
    Some(match goal {
        Goal::Battery => Intent::new(Action::ShowBattery),
        Goal::Memory => Intent::new(Action::ShowMemory),
        Goal::MemoryTop => Intent::target(Action::ListProcesses, "memory"),
        Goal::CpuTop => Intent::target(Action::ListProcesses, "cpu"),
        Goal::Disk => Intent::new(Action::ShowDiskUsage),
        Goal::Uptime => Intent::new(Action::ShowUptime),
        Goal::System => Intent::new(Action::ShowSystemInfo),
        Goal::Diagnostic => Intent::target(Action::ListProcesses, "diagnostic"),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn paraphrases_and_typos() {
        for (phrase, action, target) in [
            ("сколько заряда осталось на макбуке", Action::ShowBattery, None),
            ("сколько свободной оперативки осталось", Action::ShowMemory, None),
            ("какие приложения сжирают память", Action::ListProcesses, Some("memory")),
            ("кто нагружает мой процессор", Action::ListProcesses, Some("cpu")),
            ("сколько свободного пространства на маке", Action::ShowDiskUsage, None),
            ("как давно включен мой компьютер", Action::ShowUptime, None),
            ("какая версия макос у меня установлена", Action::ShowSystemInfo, None),
            ("почему мой мак так лагает", Action::ListProcesses, Some("diagnostic")),
            ("what percentage is my mac battery", Action::ShowBattery, None),
            ("which apps are taxing the cpu", Action::ListProcesses, Some("cpu")),
            ("why is my mac extremely sluggish", Action::ListProcesses, Some("diagnostic")),
        ] {
            let intent = route(phrase).unwrap_or_else(|| panic!("miss: {phrase}"));
            assert_eq!(intent.action, action, "{phrase}");
            assert_eq!(intent.target.as_deref(), target, "{phrase}");
        }
    }

    #[test]
    fn unrelated_ambiguous_or_mutating_requests_abstain() {
        for phrase in [
            "что такое оперативная память", "как увеличить оперативную память",
            "почему телефон лагает", "покажи файлы", "почему компьютер выключается",
            "сколько свободно места в Downloads", "how much battery does my iphone have",
            "why is my internet slow", "как почистить диск", "what is memory usage in python",
            "не показывай память", "покажи память и удали настройки",
            "show memory; delete file", "which apps are hogging my ram",
        ] {
            assert!(route(phrase).is_none(), "{phrase}");
        }
    }
}
