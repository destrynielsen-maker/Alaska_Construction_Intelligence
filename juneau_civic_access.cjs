const { chromium } = require("playwright");

const HOME = "https://cityandboroughofjuneauak-energovweb.tylerhost.net/apps/selfservice";
const HOST = new URL(HOME).origin;
const SEARCH_PATH = "/apps/selfservice/api/energov/search/search";
const TENANT = "EnerGovProd";
const PAGE_SIZE = 25;
const MAX_PAGES = 60;
const DENIED = new Set([401, 403, 429]);
const FIELDS = [
  "CaseId", "CaseNumber", "CaseType", "CaseWorkclass", "CaseStatus", "IssueDate",
  "ModuleName", "ProjectName", "CaseName",
];

function dateInput(value) {
  if (!/^\d{4}-\d{2}-\d{2}T0[89]:00:00\.000Z$/.test(value || "")) {
    throw Error("Expected Juneau civil midnight converted to UTC");
  }
  return value;
}

function criteriaFor(template, start, end, pageNumber) {
  return {
    ...template,
    Keyword: "",
    ExactMatch: true,
    SearchModule: 2,
    FilterModule: 1,
    SearchMainAddress: false,
    PageNumber: 0,
    PageSize: 0,
    SortBy: "relevance",
    SortAscending: true,
    PermitCriteria: {
      ...template.PermitCriteria,
      PermitTypeId: "none",
      PermitStatusId: "none",
      IssueDateFrom: dateInput(start),
      IssueDateTo: dateInput(end),
      SearchMainAddress: false,
      EnableDescriptionSearch: false,
      PageNumber: pageNumber,
      PageSize: PAGE_SIZE,
      SortBy: "PermitNumber.keyword",
      SortAscending: false,
    },
  };
}

function validatePage(result, pageNumber, previous) {
  if (typeof result !== "object" || result === null) throw Error("Invalid official search result");
  const count = result.TotalFound;
  const pages = result.TotalPages;
  if (!Number.isSafeInteger(count) || count < 0 || !Number.isSafeInteger(pages) || pages < 0 ||
      pages > MAX_PAGES || (pages !== Math.ceil(count / PAGE_SIZE) && !(count === 0 && pages === 1)) ||
      !Array.isArray(result.EntityResults)) {
    throw Error("Official search pagination metadata did not reconcile");
  }
  if (previous && (previous.count !== count || previous.pages !== pages)) {
    throw Error("Official permit count changed during pagination");
  }
  if (result.EntityResults.length !== Math.min(PAGE_SIZE, Math.max(0, count - (pageNumber - 1) * PAGE_SIZE))) {
    throw Error("Official permit search returned an incomplete page");
  }
  if (pageNumber > Math.max(1, pages)) throw Error("Official search returned an unexpected page");
  return { count, pages };
}

async function collect(start, end) {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    const page = await browser.newPage();
    const rejected = [];
    page.on("response", (response) => {
      if (new URL(response.url()).origin === HOST && DENIED.has(response.status())) rejected.push(response.status());
    });
    const guard = async () => {
      if (rejected.length) throw Error("Public permit portal restricted guest access: HTTP " + rejected[0]);
      if (new URL(page.url()).origin !== HOST) throw Error("Unexpected official permit portal redirect");
      const text = await page.locator("body").innerText({ timeout: 5000 });
      if (/access denied|captcha|verify you are human|authentication required/i.test(text)) {
        throw Error("Official permit portal requires verification or authentication");
      }
    };

    const metadata = page.waitForResponse(
      (response) => new URL(response.url()).origin === HOST &&
        /\/api\/energov\/search\/criteria$/i.test(new URL(response.url()).pathname),
      { timeout: 20_000 }
    );
    const [landing, source] = await Promise.all([
      page.goto(HOME + "#/search", { waitUntil: "domcontentloaded", timeout: 20_000 }),
      metadata,
    ]);
    await guard();
    if (landing?.status() !== 200 || source.status() !== 200) throw Error("Official guest permit search is unavailable");
    const template = await source.json();
    if (template.Success !== true || !Object.hasOwn(template.Result?.PermitCriteria || {}, "IssueDateFrom") ||
        !Object.hasOwn(template.Result.PermitCriteria, "IssueDateTo")) {
      throw Error("Official guest search did not publish issue-date criteria");
    }

    // This is the same public permit search endpoint and tenant used by the
    // publisher's guest search page. No authentication is performed.
    const search = new URL("./search", source.url());
    if (search.origin !== HOST || search.pathname.toLowerCase() !== SEARCH_PATH) {
      throw Error("Unexpected public permit query endpoint");
    }
    let meta, pageNumber = 1;
    const records = [];
    do {
      const data = criteriaFor(template.Result, start, end, pageNumber);
      const response = await page.evaluate(async ({ url, tenant, data }) => {
        const obtained = await fetch(url, {
          method: "POST",
          headers: {
            "Content-Type": "application/json;charset=UTF-8",
            Accept: "application/json, text/plain, */*",
            tenantId: "1",
            tenantName: tenant,
            "Tyler-TenantUrl": "Home",
            "Tyler-Tenant-Culture": "en-US",
          },
          body: JSON.stringify(data),
          signal: AbortSignal.timeout(18_000),
        });
        return { status: obtained.status, result: obtained.status === 200 ? await obtained.json() : null };
      }, { url: search.href, tenant: TENANT, data });
      await guard();
      if (response.status !== 200 || response.result?.Success !== true) {
        throw Error("Public guest permit search did not return successful results (HTTP " + response.status + ")");
      }
      const result = response.result.Result;
      meta = validatePage(result, pageNumber, meta);
      for (const row of result.EntityResults) {
        if (typeof row !== "object" || row === null) throw Error("Invalid official permit row");
        const safeValues = Object.fromEntries(FIELDS.map((field) => [field, row[field] ?? null]));
        // Preserve only the public case's site address and locality. The
        // Python adapter chooses the address roles verified in this source.
        const address = row.Address;
        if (address && typeof address === "object") {
          safeValues.AddressRole = address.AddressTypeName ?? null;
          safeValues.WorksiteAddress = address.FullAddress ?? row.AddressDisplay ?? null;
          safeValues.WorksiteCity = address.City ?? null;
        }
        records.push(safeValues);
      }
      pageNumber++;
    } while (pageNumber <= meta.pages);

    return { ...meta, records };
  } finally {
    await browser.close();
  }
}

if (require.main === module) {
  const [start, end] = process.argv.slice(2);
  collect(start, end).then(
    (snapshot) => console.log(JSON.stringify(snapshot)),
    (error) => {
      console.error(String(error.message || "Official permit browser failed").split("\n", 1)[0]);
      process.exitCode = 1;
    }
  );
}
