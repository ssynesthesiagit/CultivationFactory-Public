export function paper(el, sheet, folded = false) {
  const title = sheet.name + " · " + sheet.place;
  const content = el("article", { className: "loose-paper" },
    !folded && el("h3", {}, title), el("small", {}, sheet.looks), el("div", {}, sheet.about));
  return folded ? el("li", { className: "entry" }, el("details", {}, el("summary", {}, title), content)) : content;
}
