function storageKey(endpoint) {
  return `stitch.${endpoint}.mergeSelection`;
}

function isSelectionEntry(entry) {
  return Number.isInteger(entry?.id);
}

export function getRememberedMergeSelection(endpoint) {
  let stored;
  try {
    stored = JSON.parse(window.sessionStorage.getItem(storageKey(endpoint)));
  } catch {
    return [];
  }
  return Array.isArray(stored) ? stored.filter(isSelectionEntry) : [];
}

export function rememberMergeSelection(endpoint, selection) {
  try {
    if (selection.length) {
      window.sessionStorage.setItem(
        storageKey(endpoint),
        JSON.stringify(selection),
      );
    } else {
      window.sessionStorage.removeItem(storageKey(endpoint));
    }
  } catch {
    void 0;
  }
}
