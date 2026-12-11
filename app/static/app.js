const $ = (id) => document.getElementById(id);
const response = $("response");

function show(data, isError = false) {
  response.classList.toggle("error", isError);
  response.textContent = typeof data === "string" ? data : JSON.stringify(data, null, 2);
}

async function api(path, options = {}) {
  try {
    const response = await fetch(path, options);
    const data = await response.json().catch(() => ({ detail: "The server returned no JSON response." }));
    if (!response.ok) {
      show(data, true);
      return null;
    }
    show(data);
    return data;
  } catch (error) {
    show(error.message, true);
    return null;
  }
}

function code() {
  return $("voucher-code").value.trim();
}

$("issue-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = await api("/vouchers", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ amount_cents: Number($("issue-amount").value), currency: "ZAR" })
  });
  if (data?.code) $("voucher-code").value = data.code;
});

$("balance-button").addEventListener("click", () => {
  if (code()) api(`/vouchers/${encodeURIComponent(code())}/balance`);
  else show("Enter or issue a voucher code first.", true);
});

$("ledger-button").addEventListener("click", () => {
  if (code()) api(`/vouchers/${encodeURIComponent(code())}/ledger`);
  else show("Enter or issue a voucher code first.", true);
});

async function transaction(action) {
  if (!code()) {
    show("Enter or issue a voucher code first.", true);
    return;
  }
  const key = $("idempotency-key").value.trim();
  const headers = { "Content-Type": "application/json" };
  if (key) headers["Idempotency-Key"] = key;
  await api(`/vouchers/${encodeURIComponent(code())}/${action}`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      amount_cents: Number($("transaction-amount").value),
      reference: $("reference").value.trim() || null
    })
  });
}

$("redeem-button").addEventListener("click", () => transaction("redeem"));
$("refund-button").addEventListener("click", () => transaction("refund"));
$("clear-button").addEventListener("click", () => show("No request yet."));
