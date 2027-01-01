//! How many pages of a catalog one crawl may read.
//!
//! The limit protects somebody else's server from an endless crawl. It must
//! never decide how much of the catalog gets counted: a fixed 500 pages did
//! exactly that from October 2026, when the Bazaar outgrew it.

/// What a crawl may read when the catalog does not say how big it is.
const PAGES_WITHOUT_A_TOTAL: u64 = 500;

/// Room for a catalog that grows while it is being read.
const SPARE_PAGES: u64 = 50;

/// The most any crawl reads, whatever the catalog claims. At half a second
/// between pages this is under an hour of polite reading.
const ABSOLUTE_MAX_PAGES: u64 = 3_000;

/// The page limit for one crawl, fixed from the first total the catalog gives.
/// Fixed, so a total that keeps growing cannot keep the crawl alive.
pub fn page_budget(first_total: Option<u64>, page_size: u64) -> u64 {
    match first_total {
        None => PAGES_WITHOUT_A_TOTAL,
        Some(total) => total
            .div_ceil(page_size.max(1))
            .saturating_add(SPARE_PAGES)
            .min(ABSOLUTE_MAX_PAGES),
    }
}

#[cfg(test)]
mod tests {
    use super::page_budget;

    #[test]
    fn covers_december() {
        assert_eq!(page_budget(Some(60_075), 100), 651);
    }

    #[test]
    fn covers_the_october_peak() {
        assert!(page_budget(Some(94_034), 100) >= 941);
    }

    #[test]
    fn a_runaway_total_still_ends() {
        assert_eq!(page_budget(Some(u64::MAX), 100), 3_000);
    }

    #[test]
    fn no_total_keeps_the_old_limit() {
        assert_eq!(page_budget(None, 100), 500);
    }

    #[test]
    fn a_zero_page_size_does_not_panic() {
        assert_eq!(page_budget(Some(10), 0), 60);
    }
}
