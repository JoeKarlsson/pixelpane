// The not-found page: just the header's status pill and the footer's version.
pollBoard().then(h => h && showStatus(h))   // unreachable: the header says Board offline
  .finally(() => { document.body.getBoundingClientRect(); document.documentElement.classList.remove('preload'); });   // transitions only after the first render
