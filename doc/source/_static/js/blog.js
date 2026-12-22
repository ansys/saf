document.addEventListener("DOMContentLoaded", () => {
  const filters = document.getElementById("blog-filters");
  const container = document.getElementById("blog-container");
  if (!filters || !container) return;

  const cards = [...container.querySelectorAll(".saf-blog-card")];
  const checkboxes = [...filters.querySelectorAll('input[type="checkbox"]')];
  const fields = [...new Set(checkboxes.map((input) => input.name))];

  function updatePosts() {
    const selected = Object.fromEntries(
      fields.map((field) => [
        field,
        checkboxes
          .filter((input) => input.name === field && input.checked)
          .map((input) => input.value),
      ]),
    );
    let visible = 0;
    for (const card of cards) {
      card.hidden = !fields.every(
        (field) =>
          selected[field].length === 0 ||
          card.dataset[field].split(",").some((value) => selected[field].includes(value)),
      );
      if (!card.hidden) visible += 1;
    }
    document.getElementById("blog-results").textContent =
      `${visible} ${visible === 1 ? "post" : "posts"}`;
    document.getElementById("blog-no-results").hidden = visible !== 0;
  }

  filters.hidden = false;
  filters.addEventListener("change", updatePosts);
  filters.addEventListener("reset", () => {
    for (const input of checkboxes) input.checked = false;
    updatePosts();
  });
  updatePosts();
});
