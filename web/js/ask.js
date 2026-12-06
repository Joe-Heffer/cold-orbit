// A confirmation in the page. window.confirm() is silently refused in sandboxed frames, which
// made buttons that depend on it look dead, so every confirmation goes through here instead.
// Resolves true on the confirm button and false on Cancel, Esc or a click outside.
export function ask(message, { yes = "OK", no = "Cancel" } = {}) {
  const d = document.getElementById("ask");
  return new Promise((resolve) => {
    d.innerHTML = `<p></p><div class="row end"><button data-no></button><button class="primary" data-yes></button></div>`;
    d.querySelector("p").textContent = message;
    d.querySelector("[data-no]").textContent = no;
    d.querySelector("[data-yes]").textContent = yes;
    let answer = false;
    d.querySelector("[data-yes]").onclick = () => { answer = true; d.close(); };
    d.querySelector("[data-no]").onclick = () => d.close();
    d.addEventListener("close", () => resolve(answer), { once: true });
    d.showModal();
    d.querySelector("[data-yes]").focus();
  });
}
