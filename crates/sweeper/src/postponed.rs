//! Agents no IPFS gateway would answer for, asked about again at the end.
//!
//! On 2026-12-18 `gateway.pinata.cloud` served 643 of mainnet's `ipfs://`
//! documents and turned 772 away. Leaving a gateway alone while it asks us to
//! wait keeps the sweep moving, but on its own it would record everyone who
//! arrived during a wait as our error. So they are set aside, and asked about
//! once the others are done.

use std::collections::VecDeque;
use std::time::Duration;

use futures::stream::{self, Stream};
use probe::FetchOutcome;
use tokio::time::Instant;

/// The longest a run spends on this. Long enough to sit out one full wait
/// (`probe` leaves a gateway alone for an hour at most) and then ask.
pub const BUDGET: Duration = Duration::from_secs(90 * 60);

/// Kept free at the end of the window, for closing the run.
const MARGIN: Duration = Duration::from_secs(10 * 60);

/// The shortest pause after being turned away, whatever the gateway said.
pub const PAUSE: Duration = Duration::from_secs(60);

pub type Agent<S> = (u64, S, FetchOutcome);

/// How long there is for this, given the run's window and the time it has used.
pub fn budget(window: Duration, used: Duration) -> Duration {
    BUDGET.min(window.saturating_sub(used).saturating_sub(MARGIN))
}

/// Ask about each agent again until a gateway answers or `until` comes. Every
/// agent comes out exactly once; one that ran out of time keeps the last thing
/// we saw. `free_at` is when a gateway may next be asked, `None` for now.
pub fn ask_again<S>(
    agents: Vec<Agent<S>>,
    until: Instant,
    pause: Duration,
    free_at: impl Fn() -> Option<Instant>,
    fetch: impl AsyncFn(&S) -> FetchOutcome,
) -> impl Stream<Item = Agent<S>> {
    let start = (VecDeque::from(agents), Instant::now(), free_at, fetch);
    stream::unfold(
        start,
        move |(mut queue, mut next, free_at, fetch)| async move {
            loop {
                let (id, agent, last) = queue.pop_front()?;
                let at = free_at().map_or(next, |free| free.max(next));
                tokio::time::sleep_until(at.min(until)).await;
                if Instant::now() >= until {
                    return Some(((id, agent, last), (queue, next, free_at, fetch)));
                }
                let outcome = fetch(&agent).await;
                if outcome.no_gateway_answered() {
                    next = Instant::now() + pause;
                    queue.push_back((id, agent, outcome));
                    continue;
                }
                return Some(((id, agent, outcome), (queue, next, free_at, fetch)));
            }
        },
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use futures::StreamExt;
    use std::cell::Cell;

    fn outcome(status: u16) -> FetchOutcome {
        FetchOutcome {
            scheme: "ipfs".into(),
            request_url: Some("https://gw/ipfs/x".into()),
            final_url: None,
            http_status: (status == 200).then_some(200),
            retry_after_secs: None,
            content_type: None,
            headers: serde_json::Value::Null,
            body: None,
            body_sha256: None,
            truncated: false,
            error: (status != 200).then(|| "ipfs_all_gateways_failed".into()),
            elapsed_ms: None,
            via_gateway: None,
            inline_decode: None,
            gateway_attempts: vec![probe::GatewayAttempt {
                gateway: "https://gw/ipfs/".into(),
                http_status: Some(status),
                error: None,
            }],
        }
    }

    fn agents(n: u64) -> Vec<Agent<u64>> {
        (0..n).map(|id| (id, id, outcome(429))).collect()
    }

    fn soon(ms: u64) -> Instant {
        Instant::now() + Duration::from_millis(ms)
    }

    const SHORT: Duration = Duration::from_millis(50);

    #[tokio::test]
    async fn everyone_is_asked_once_the_gateway_is_free() {
        let free = soon(150);
        let gateway = || (Instant::now() < free).then_some(free);
        let early = Cell::new(0);
        let out: Vec<_> = ask_again(agents(20), soon(10_000), SHORT, gateway, async |_| {
            early.set(early.get() + u32::from(Instant::now() < free));
            outcome(200)
        })
        .collect()
        .await;
        assert_eq!(early.get(), 0, "asked before the wait was over");
        assert!(out.iter().all(|a| a.2.http_status == Some(200)));
        let mut ids: Vec<_> = out.iter().map(|a| a.0).collect();
        ids.sort();
        assert_eq!(ids, (0..20).collect::<Vec<_>>());
    }

    #[tokio::test]
    async fn a_gateway_that_never_answers_ends_on_time_and_is_not_hammered() {
        let asked = Cell::new(0);
        let out: Vec<_> = ask_again(
            agents(20),
            soon(300),
            SHORT,
            || None,
            async |_| {
                asked.set(asked.get() + 1);
                outcome(429)
            },
        )
        .collect()
        .await;
        assert_eq!(out.len(), 20, "every agent is still recorded");
        assert!(out.iter().all(|a| a.2.error.is_some()));
        assert!(asked.get() <= 7, "asked {} times in 300 ms", asked.get());
    }

    #[tokio::test]
    async fn a_document_a_gateway_does_not_have_is_an_answer() {
        let asked = Cell::new(0);
        let out: Vec<_> = ask_again(
            agents(3),
            soon(10_000),
            SHORT,
            || None,
            async |_| {
                asked.set(asked.get() + 1);
                outcome(404)
            },
        )
        .collect()
        .await;
        assert_eq!((out.len(), asked.get()), (3, 3));
    }

    #[test]
    fn the_budget_never_runs_past_the_window() {
        let h = |n: u64| Duration::from_secs(n * 3600);
        assert_eq!(budget(h(24), h(12)), BUDGET);
        assert_eq!(budget(h(12), h(11)), Duration::from_secs(50 * 60));
        assert_eq!(budget(h(12), h(13)), Duration::ZERO);
    }
}
