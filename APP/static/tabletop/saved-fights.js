// The saved fights, on the table and on the Combat page: open one, or check some and delete them.
import {enc} from "./api.js?v=menuspeed6f3";
import {h, relayed} from "./dom.js?v=tablelook1";

const nameOf = row => row.display_name && !row.display_name.startsWith("match:") ? row.display_name : "Saved fight";

/** "played 5 min ago", "played yesterday": when a fight was last played (UTC ISO), in plain words. */
export function playedAgo(iso, now = Date.now()) {
  const when = iso ? new Date(iso) : null;
  if (!when || Number.isNaN(when.getTime())) return "";
  const seconds = Math.max(0, Math.round((now - when.getTime()) / 1000));
  if (seconds < 60) return "played just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `played ${minutes} min ago`;
  const midnight = new Date(now);
  midnight.setHours(0, 0, 0, 0);
  if (when >= midnight) {
    const hours = Math.floor(minutes / 60);
    return `played ${hours} hour${hours === 1 ? "" : "s"} ago`;
  }
  const yesterday = new Date(midnight);
  yesterday.setDate(yesterday.getDate() - 1);
  if (when >= yesterday) return "played yesterday";
  const days = Math.max(2, Math.floor(seconds / 86400));
  if (days < 7) return `played ${days} days ago`;
  return `played on ${when.toLocaleDateString(undefined, {month: "short", day: "numeric"})}`;
}

/** `rows` as the API sends them, newest first. `open(id)` opens a fight; `changed(ids)` hears which are gone, `failed(error)` why one is not. */
export function showSavedFights(host, rows, {api, open, changed, failed}) {
  if (!rows.length) return host.replaceChildren(h("p", {class: "none"}, "No saved fights."));
  const boxes = rows.map(row => h("input", {type: "checkbox", "aria-label": `Select ${nameOf(row)}`, onchange: count}));
  const all = h("input", {type: "checkbox", onchange: () => { for (const box of boxes) box.checked = all.checked; count(); }});
  const remove = h("button", {type: "button", class: "delete", onclick: clear});
  function count() {
    const many = boxes.filter(box => box.checked).length;
    all.checked = many === rows.length;
    all.indeterminate = many > 0 && !all.checked;
    remove.disabled = !many;
    remove.textContent = many ? `Delete ${many}` : "Delete";
  }
  async function clear() {
    const picked = rows.filter((_, i) => boxes[i].checked), gone = [];
    if (!confirm(picked.length === 1 ? `Delete the saved fight “${nameOf(picked[0])}”?` : `Delete ${picked.length} saved fights?`)) return;
    remove.disabled = true;
    try {
      for (const row of picked) {
        await api(`/api/tabletop/matches/${enc(row.match_id)}`, {method: "DELETE"});
        gone.push(row.match_id);
      }
    } catch (error) { failed(error); }
    changed(gone);
  }
  count();
  const own = !relayed(); // fights are deleted on the game's own computer
  host.replaceChildren(...(own ? [h("div", {class: "pick"}, h("label", null, all, "Select all"), remove)] : []), ...rows.map((row, i) =>
    h("div", {class: "fight"}, own && h("label", null, boxes[i]), h("button", {type: "button", class: "open", onclick: () => open(row.match_id)}, h("b", null, nameOf(row)),
      h("small", null, [row.unavailable_message || (row.status === "COMPLETE" ? "finished" : ""), playedAgo(row.last_played_at)].filter(Boolean).join(" · "))))));
}
