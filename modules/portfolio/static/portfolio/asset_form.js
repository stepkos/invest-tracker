// Asset form helpers: choices that follow the asset type, "required"/"optional" marks with a
// hint per field, and symbol suggestions from Yahoo, CoinGecko or the currency list.
// Visibility of the metal fields is Unfold's `conditional_fields`, not this script.
(() => {
  "use strict";

  const configElement = document.getElementById("asset-form-config");
  const form = document.getElementById("asset_form");
  if (!configElement || !form) return;
  const config = JSON.parse(configElement.textContent);

  const field = (name) => form.querySelector(`[name="${name}"]`);
  const inputs = {
    type: field("asset_type"),
    name: field("name"),
    source: field("price_source"),
    symbol: field("source_symbol"),
    currency: field("quote_currency"),
    unit: field("unit"),
    priceUnit: field("price_unit"),
    fineWeight: field("fine_weight"),
    fineWeightUnit: field("fine_weight_unit"),
    premium: field("premium_percent"),
  };
  if (!inputs.type || !inputs.source || !inputs.unit) return;

  const symbolList = document.getElementById("asset-symbol-suggestions");
  const currencyList = document.getElementById("asset-currency-suggestions");

  // --- Small DOM helpers -------------------------------------------------------------------

  const fireChange = (element) => element.dispatchEvent(new Event("change", { bubbles: true }));

  const fieldBox = (input) => input.closest(".grow") || input.parentElement;

  const label = (input) => form.querySelector(`label[for="${input.id}"]`);

  // Puts a "*" or "optional" mark after the field's label.
  const setMark = (input, required) => {
    const element = input && label(input);
    if (!element) return;
    element.querySelectorAll("[data-asset-mark], span.text-red-600").forEach((mark) => mark.remove());
    const mark = document.createElement("span");
    mark.dataset.assetMark = "";
    if (required) {
      mark.className = "text-red-600 dark:text-red-500";
      mark.textContent = "*";
    } else {
      mark.textContent = " optional";
      mark.style.cssText = "font-weight:400;font-size:.75rem;opacity:.6;margin-left:.25rem";
    }
    element.append(mark);
  };

  // The field's row: the nearest ancestor that also holds its label.
  const fieldRow = (input) => {
    const element = label(input);
    let row = input.parentElement;
    while (row && element && !row.contains(element)) row = row.parentElement;
    return row || input.parentElement;
  };

  // Replaces the field's help text with `text`.
  const setHint = (input, text) => {
    if (!input) return;
    const row = fieldRow(input);
    let hint = row.querySelector("[data-asset-hint]");
    if (!hint) {
      hint = row.querySelector("div.leading-relaxed");
      if (!hint) {
        hint = document.createElement("div");
        hint.className = "leading-relaxed mt-2 text-xs";
        const box = input.closest(".grow") || input.parentElement;
        box.insertBefore(hint, box.querySelector(":scope > .text-red-600"));
      }
      hint.dataset.assetHint = "";
    }
    hint.textContent = text;
  };

  const describe = (input, required, hint) => {
    setMark(input, required);
    setHint(input, hint);
  };

  // Rebuilds a select: a blank "Default: X" option, then the other `values`. The default
  // itself is not listed again; a stored value equal to it shows as the blank option, which
  // saves the same. `keepUnknown` keeps a stored value that does not fit (on page load, so
  // it is never dropped silently).
  const fillSelect = (select, values, labels, defaultValue, keepUnknown) => {
    const current = select.value;
    const others = values.filter((value) => value !== defaultValue);
    if (keepUnknown && current && current !== defaultValue && !others.includes(current)) {
      others.push(current);
    }
    const blankLabel = defaultValue ? `Default: ${labels[defaultValue] || defaultValue}` : "---------";
    select.replaceChildren(
      new Option(blankLabel, ""),
      ...others.map((value) => new Option(labels[value] || value, value)),
    );
    select.value = others.includes(current) ? current : "";
    if (select.value !== current) fireChange(select);
  };

  // --- Rules -------------------------------------------------------------------------------

  const typeRules = () => config.types[inputs.type.value];
  const defaults = () => (typeRules() || {}).defaults || {};
  const effectiveSource = () => inputs.source.value || defaults().price_source || "";
  const effectiveUnit = () => inputs.unit.value || defaults().unit || "";
  const isMetal = () => config.metalTypes.includes(inputs.type.value);
  const isCash = () => inputs.type.value === "currency";

  const updateChoices = (keepUnknown) => {
    const rules = typeRules();
    const sourceLabels = config.sourceLabels;
    const unitLabels = config.unitLabels;
    if (!rules) {
      fillSelect(inputs.source, Object.keys(sourceLabels), sourceLabels, "", keepUnknown);
      fillSelect(inputs.unit, Object.keys(unitLabels), unitLabels, "", keepUnknown);
      return;
    }
    fillSelect(inputs.source, rules.sources, sourceLabels, rules.defaults.price_source, keepUnknown);
    fillSelect(inputs.unit, rules.units, unitLabels, rules.defaults.unit, keepUnknown);
  };

  const updatePriceUnitDefault = (keepUnknown) => {
    if (!inputs.priceUnit || !isMetal()) return;
    const value =
      config.metalSourcePriceUnits[effectiveSource()] || defaults().price_unit || "";
    fillSelect(inputs.priceUnit, ["gram", "troy_oz"], config.unitLabels, value, keepUnknown);
  };

  const updateHints = () => {
    const rules = typeRules();
    const typeDefaults = defaults();
    const source = effectiveSource();
    const sourceLabel = config.sourceLabels[source] || source;

    if (!rules) {
      describe(inputs.source, false, "Choose the asset type first.");
      describe(inputs.symbol, false, "Choose the asset type first.");
      describe(inputs.currency, false, "Choose the asset type first.");
      describe(inputs.unit, false, "Choose the asset type first.");
      return;
    }

    describe(
      inputs.source,
      false,
      "Where the daily price comes from. Manual entry means you type prices in yourself.",
    );

    // Source symbol.
    const symbolHint = config.symbolHints[source] || "";
    const symbolOptional = config.symbolOptionalSources.includes(source);
    if (isCash()) {
      describe(inputs.symbol, true, "Currency code of the cash, e.g. EUR. PLN is always worth 1.");
      inputs.symbol.placeholder = "e.g. EUR";
    } else if (symbolOptional) {
      describe(inputs.symbol, false, symbolHint);
      inputs.symbol.placeholder = "";
    } else if (typeDefaults.source_symbol && !inputs.source.value) {
      describe(inputs.symbol, false, `Leave blank for ${typeDefaults.source_symbol}. ${symbolHint}`);
      inputs.symbol.placeholder = typeDefaults.source_symbol;
    } else {
      describe(inputs.symbol, true, `Needed by ${sourceLabel}. ${symbolHint}`);
      inputs.symbol.placeholder = { yahoo: "e.g. NVDA", coingecko: "e.g. bitcoin" }[source] || "";
    }

    // Quote currency. Unfold hides it for cash (it is the symbol) and for sources that
    // always price in PLN; Yahoo tells it, so only manual prices need it typed.
    if (inputs.currency) {
      if (source === "yahoo") {
        describe(inputs.currency, false, "Filled in from Yahoo when you pick or type a symbol (USD for NVDA, PLN for CDR.WA, GBP for pence lines). Leave blank to let Yahoo decide on save.");
        inputs.currency.placeholder = "from Yahoo";
      } else {
        describe(inputs.currency, true, "Currency of the prices you enter, e.g. PLN.");
        inputs.currency.placeholder = "e.g. PLN";
      }
    }

    // Unit.
    if (rules.units.length === 1) {
      describe(inputs.unit, false, "The only unit for this type.");
    } else {
      describe(inputs.unit, false, `Unit of the quantity in snapshots. Pick "${config.unitLabels.piece}" for coins and bars counted in pieces.`);
    }

    // Metal fields (shown by Unfold only for metals / pieces).
    if (isMetal()) {
      describe(inputs.priceUnit, false, "Unit the source quotes: NBP gold per gram, Yahoo GC=F and SI=F per troy ounce. The default follows the price source.");
      const piece = effectiveUnit() === "piece";
      describe(inputs.fineWeight, piece, "Fine metal in one coin or bar, e.g. 1 for a 1 oz coin.");
      describe(inputs.fineWeightUnit, piece, "Unit of the fine weight above.");
      describe(inputs.premium, false, "Value above spot in %, e.g. 5. Leave 0 for the spot value.");
    }
  };

  // Bond terms only matter for treasury bonds.
  const updateInlines = () => {
    const bondTerms = document.getElementById("bond_series-group");
    if (bondTerms) bondTerms.hidden = Boolean(inputs.type.value) && inputs.type.value !== "bond";
  };

  const update = (keepUnknown) => {
    updateChoices(keepUnknown);
    updateInlines();
    updatePriceUnitDefault(keepUnknown);
    updateHints();
    updateSymbolList();
  };

  // --- Suggestions -------------------------------------------------------------------------

  const fillList = (list, items) => {
    list.replaceChildren(
      ...items.map((item) => {
        const option = document.createElement("option");
        option.value = item.symbol;
        option.label = [item.name, item.detail].filter(Boolean).join(" · ");
        return option;
      }),
    );
  };

  const currencyItems = Object.entries(config.currencies).map(([symbol, name]) => ({ symbol, name }));
  let lastResults = [];

  function updateSymbolList() {
    if (!inputs.symbol) return;
    const source = effectiveSource();
    if (isCash() || source === "nbp_fx") {
      inputs.symbol.setAttribute("list", currencyList.id);
    } else if (config.searchableSources.includes(source)) {
      inputs.symbol.setAttribute("list", symbolList.id);
    } else {
      inputs.symbol.removeAttribute("list");
    }
  }

  let searchTimer = null;
  let searchController = null;
  const search = () => {
    const source = effectiveSource();
    const query = inputs.symbol.value.trim();
    if (!config.searchableSources.includes(source) || query.length < config.searchMinLength) return;
    if (lastResults.some((item) => item.symbol === query)) return; // a suggestion was picked
    clearTimeout(searchTimer);
    searchTimer = setTimeout(async () => {
      searchController?.abort();
      searchController = new AbortController();
      const params = new URLSearchParams({ source, q: query, type: inputs.type.value });
      const url = `${config.searchUrl}?${params}`;
      try {
        const response = await fetch(url, { signal: searchController.signal });
        if (!response.ok) return;
        lastResults = (await response.json()).results;
        fillList(symbolList, lastResults);
      } catch (error) {
        if (error.name !== "AbortError") console.warn("Symbol search failed", error);
      }
    }, 300);
  };

  // A Yahoo symbol fills a blank quote currency with the currency Yahoo prices it in.
  let currencyController = null;
  const lookUpCurrency = async () => {
    if (!inputs.currency || inputs.currency.value.trim() || effectiveSource() !== "yahoo") return;
    const symbol = inputs.symbol.value.trim() || (inputs.source.value ? "" : defaults().source_symbol || "");
    if (!symbol) return;
    currencyController?.abort();
    currencyController = new AbortController();
    try {
      const url = `${config.currencyUrl}?${new URLSearchParams({ symbol })}`;
      const response = await fetch(url, { signal: currencyController.signal });
      if (!response.ok) return;
      const { currency } = await response.json();
      if (currency && !inputs.currency.value.trim()) {
        inputs.currency.value = currency;
        fireChange(inputs.currency);
      }
    } catch (error) {
      if (error.name !== "AbortError") console.warn("Currency lookup failed", error);
    }
  };

  // Picking a suggestion fills a blank name.
  const fillNameFromSymbol = () => {
    if (!inputs.name || inputs.name.value.trim()) return;
    const symbol = inputs.symbol.value.trim();
    if (isCash()) {
      if (symbol) inputs.name.value = `Cash ${symbol.toUpperCase()}`;
      return;
    }
    const picked = lastResults.find((item) => item.symbol === symbol);
    if (picked) inputs.name.value = picked.name;
  };

  // --- Wiring ------------------------------------------------------------------------------

  fillList(currencyList, currencyItems);
  if (inputs.currency) inputs.currency.setAttribute("list", currencyList.id);

  inputs.type.addEventListener("change", () => update(false));
  inputs.source.addEventListener("change", () => {
    updatePriceUnitDefault(false);
    lookUpCurrency();
    updateHints();
    updateSymbolList();
  });
  inputs.unit.addEventListener("change", updateHints);
  if (inputs.symbol) {
    inputs.symbol.addEventListener("input", search);
    inputs.symbol.addEventListener("change", () => {
      fillNameFromSymbol();
      lookUpCurrency();
    });
  }
  inputs.currency?.addEventListener("blur", () => {
    inputs.currency.value = inputs.currency.value.trim().toUpperCase();
  });
  inputs.symbol?.addEventListener("blur", () => {
    if (isCash()) inputs.symbol.value = inputs.symbol.value.trim().toUpperCase();
  });

  update(true);
})();
