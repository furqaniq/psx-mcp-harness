(function () {
  var form = document.getElementById("ask-form");
  if (!form) return;

  var input = document.getElementById("ask-input");
  var log = document.getElementById("chat-log");
  var clearBtn = document.getElementById("chat-clear");

  var RESPONSES = [
    {
      keys: ["ogdc", "oil and gas", "oil & gas"],
      tool: "get_quote",
      args: 'symbol="OGDC"',
      latency: "418 ms",
      cached: true,
      rows: [
        ["price", "142.55 PKR", ""],
        ["change", "+3.20", "pos"],
        ["change_pct", "+2.30%", "pos"],
        ["open", "139.80", ""],
        ["high", "143.10", ""],
        ["low", "139.40", ""],
        ["volume", "4,812,900", ""],
        ["as_of", "2026-11-25 14:29 PKT", ""],
        ["source", "PSX Data Portal", ""]
      ]
    },
    {
      keys: ["hbl", "habib bank", "p/e", "pe ratio", "dividend"],
      tool: "get_company_financials",
      args: 'symbol="HBL"',
      latency: "1.2 s",
      cached: false,
      rows: [
        ["eps_ttm", "24.18 PKR", ""],
        ["eps_latest_q", "6.40 PKR", ""],
        ["pe", "5.30", ""],
        ["dividend_yield", "8.4%", "pos"],
        ["last_dividend", "5.00 PKR", ""],
        ["market_cap", "188.4 B PKR", ""],
        ["book_value_ps", "138.20 PKR", ""],
        ["sector", "Commercial Banks", ""],
        ["source", "PSX site · filings", ""]
      ]
    },
    {
      keys: ["cement", "sector", "lucky", "mlcf"],
      tool: "get_sector_performance",
      args: 'sector="Cement"',
      latency: "612 ms",
      cached: true,
      rows: [
        ["index_value", "43,118.60", ""],
        ["change", "+289.40", "pos"],
        ["change_pct", "+0.68%", "pos"],
        ["gainers", "LUCK +1.15% · MLCF +1.90%", "pos"],
        ["losers", "PIOC −0.40% · CHCC −0.22%", "neg"],
        ["aggregate", "18 up · 6 down", ""],
        ["as_of", "2026-11-25 14:20 PKT", ""],
        ["source", "PSX Data Portal", ""]
      ]
    },
    {
      keys: ["meezan", "mebl", "meezan bank"],
      tool: "search_symbol",
      args: 'query="meezan bank"',
      latency: "96 ms",
      cached: true,
      rows: [
        ["matches", "3", ""],
        ["MEBL", "Meezan Bank Limited · 0.98", "pos"],
        ["BAHL", "Bank Al Habib Limited · 0.41", ""],
        ["BIPL", "BankIslami Pakistan · 0.37", ""],
        ["source", "ticker index", ""]
      ]
    }
  ];

  var EMPTY =
    '<div class="chat__empty">Ask about a price, a company\'s fundamentals, or a sector.' +
    '<div class="examples" aria-label="Example questions">' +
    '<button type="button" data-q="What\'s OGDC trading at right now?">OGDC price</button>' +
    '<button type="button" data-q="What\'s the P/E ratio and dividend yield for HBL?">HBL fundamentals</button>' +
    '<button type="button" data-q="How is the cement sector performing today?">Cement sector</button>' +
    '<button type="button" data-q="quote for meezan bank">meezan bank</button>' +
    "</div></div>";

  var busy = false;

  function esc(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function pick(q) {
    var t = q.toLowerCase();
    for (var i = 0; i < RESPONSES.length; i++) {
      for (var k = 0; k < RESPONSES[i].keys.length; k++) {
        if (t.indexOf(RESPONSES[i].keys[k]) !== -1) return RESPONSES[i];
      }
    }
    return {
      keys: [],
      tool: "search_symbol",
      args: 'query="' + q.replace(/"/g, "") + '"',
      latency: "104 ms",
      cached: true,
      rows: [
        ["matches", "1", ""],
        ["OGDC", "Oil & Gas Development Company · 0.72", "pos"],
        ["source", "ticker index", ""]
      ]
    };
  }

  function atBottom() {
    log.scrollTop = log.scrollHeight;
  }

  function addUser(text) {
    var turn = document.createElement("div");
    turn.className = "turn turn--user";
    var bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;
    turn.appendChild(bubble);
    log.appendChild(turn);
  }

  function addPending() {
    var turn = document.createElement("div");
    turn.className = "turn turn--agent";
    turn.innerHTML =
      '<div class="trace trace--pending">' +
      '<span class="trace__badge">working</span>' +
      '<span class="trace__call">resolving tool…</span>' +
      '<span class="trace__status">…</span>' +
      "</div>";
    log.appendChild(turn);
    return turn;
  }

  function fillAgent(turn, r) {
    var rows = r.rows
      .map(function (row) {
        return (
          '<div class="rline"><dt>' +
          esc(row[0]) +
          '</dt><dd class="' +
          row[2] +
          '">' +
          esc(row[1]) +
          "</dd></div>"
        );
      })
      .join("");

    turn.innerHTML =
      '<div class="trace">' +
      '<span class="trace__badge">tool call</span>' +
      '<span class="trace__call"><b>' +
      esc(r.tool) +
      "</b>(" +
      esc(r.args) +
      ")</span>" +
      '<span class="trace__status">' +
      esc(r.latency) +
      (r.cached ? " · cached" : " · fresh") +
      "</span>" +
      "</div>" +
      '<div class="slip">' +
      '<div class="slip__body">' +
      rows +
      "</div>" +
      '<div class="slip__foot">Validated against schema. Data is delayed and best-effort, and is not investment advice.</div>' +
      '<div class="slip__end">END OF RESULT</div>' +
      "</div>";
  }

  function run(q) {
    q = (q || "").trim();
    if (!q) {
      input.focus();
      return;
    }
    if (busy) return;
    busy = true;

    var empty = log.querySelector(".chat__empty");
    if (empty) empty.remove();

    addUser(q);
    var pending = addPending();
    input.value = "";
    atBottom();

    window.setTimeout(function () {
      fillAgent(pending, pick(q));
      busy = false;
      atBottom();
    }, 560);
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    run(input.value);
  });

  log.addEventListener("click", function (e) {
    var btn = e.target.closest ? e.target.closest("button[data-q]") : null;
    if (btn) run(btn.getAttribute("data-q"));
  });

  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      if (busy) return;
      log.innerHTML = EMPTY;
      input.value = "";
      input.focus();
    });
  }
})();
