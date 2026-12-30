const { chromium, webkit } = require("playwright");
const assert = require("node:assert/strict"),
  fs = require("fs"),
  path = require("path"),
  os = require("os"),
  cp = require("node:child_process");
const root = path.resolve(__dirname, ".."),
  example = path.join(root, "examples/realty_examples.xlsx");
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "realty-check-"));
const url = "http://127.0.0.1:8898/";
const python = process.env.QA_PYTHON || path.join(root, ".venv/bin/python");
let server, b;
async function start() {
  const net = require("net"),
    listener = net.createServer();
  await new Promise((ok, no) =>
    listener.once("error", no).listen(8898, "127.0.0.1", ok),
  );
  await new Promise((ok) => listener.close(ok));
  server = cp.spawn(
    python,
    [
      "-m",
      "uvicorn",
      "realty.main:app",
      "--host",
      "127.0.0.1",
      "--port",
      "8898",
      "--no-access-log",
    ],
    {
      cwd: root,
      stdio: "inherit",
      env: {
        HOME: os.homedir(),
        PATH: process.env.PATH,
        REALTY_NO_ENV: "1",
        REALTY_HOME: tmp,
      },
    },
  );
  for (let i = 0; i < 80; i++) {
    if (server.exitCode !== null) throw Error("server failed");
    try {
      if (
        (await (await fetch(url + "api/health")).json()).realty === "workspace"
      )
        return;
    } catch {}
    await new Promise((ok) => setTimeout(ok, 120));
  }
  throw Error("server timeout");
}
async function stop() {
  if (server && server.exitCode === null) {
    await new Promise((ok) => {
      server.once("exit", ok);
      server.kill();
    });
  }
}
async function main() {
  await start();
  const isWebKit = process.env.WEBKIT === "1";
  b = isWebKit
    ? await webkit.launch()
    : await chromium.launch(process.env.CI ? {} : { channel: "chrome" });
  console.log("Browser", b.version());
  const p = await b.newPage({
    locale: "ru-RU",
    viewport: { width: 1440, height: 900 },
    serviceWorkers: "block",
  });
  const errors = [];
  await p.route("**/*", (r) => {
    if (r.request().url().startsWith(url)) return r.continue();
    errors.push("external request");
    return r.abort();
  });
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("console", (e) => {
    if (
      e.type() === "error" &&
      !/422|Unprocessable|Failed to load resource/.test(e.text())
    )
      errors.push(e.text().slice(0, 100));
  });
  p.setDefaultTimeout(6000);
  const click = (t) => p.getByText(t, { exact: true }).first().click(),
    see = (t) => p.getByText(t, { exact: false }).first().waitFor(),
    fill = (t, v) => p.getByLabel(t, { exact: true }).fill(v);
  async function check(name) {
    await p.evaluate(() => document.fonts.ready);
    assert(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      name + " overflow",
    );
    if (!name.includes("-") && process.env.CAPTURE === "1" && !isWebKit)
      await p.screenshot({
        animations: "disabled",
        path: path.join(root, "docs/screens/" + name + ".png"),
      });
  }
  async function file(t) {
    const [d] = await Promise.all([p.waitForEvent("download"), click(t)]);
    const f = await d.path();
    assert(fs.statSync(f).size > 500);
    return fs.readFileSync(f);
  }
  await p.goto(url);
  await see("Начните с первого объекта");
  await click("Импорт");
  const input = p.locator("input[type=file]");
  await input.setInputFiles({
    name: "invalid.xlsx",
    mimeType: "application/octet-stream",
    buffer: Buffer.from("bad"),
  });
  await see("Не удалось прочитать файл");
  await input.setInputFiles(example);
  await see("Новых 25");
  await p.getByLabel("Лист", { exact: true }).selectOption("О файле");
  await see("ошибок 3");
  await p.getByLabel("Лист", { exact: true }).selectOption("Объекты");
  await see("Новых 25");
  await check("import");
  await click("Подтвердить импорт");
  await p.locator("tbody tr").first().waitFor();
  assert.equal(await p.locator("tbody tr").count(), 25);
  await p.reload();
  await p.locator("tbody tr").first().waitFor();
  await check("catalog");
  console.log("clean, bad file, sheets, 25 records");
  await click("Импорт");
  await input.setInputFiles(example);
  await see("пропусков 25");
  await click("Отмена");
  await p.getByPlaceholder("Поиск по базе").fill("Воскресенск");
  await p
    .getByLabel("Тип недвижимости", { exact: true })
    .selectOption("Квартира");
  assert.equal(await p.locator("tbody tr").count(), 7);
  await click("Фильтры");
  await fill("Общая площадь до", "50");
  assert.equal(await p.locator("tbody tr").count(), 3);
  await click("Сбросить");
  await click("Фильтры");
  await p.locator("tbody input").nth(0).check();
  await p.locator("tbody input").nth(1).check();
  await click("Сравнить");
  await p.locator("dialog").waitFor();
  await p.getByLabel("Закрыть").click();
  await p.getByLabel("Формат экспорта").selectOption("xlsx");
  assert.equal((await file("Скачать")).subarray(0, 2).toString(), "PK");
  await click("Аналитика");
  await p.locator(".metrics").waitFor();
  await p
    .getByLabel("Тип недвижимости", { exact: true })
    .selectOption("Квартира");
  await p.locator(".metrics").waitFor();
  await check("analytics");
  await p.locator(".bar").first().click();
  await click("Объекты");
  await p.locator("tbody").waitFor();
  await p.getByPlaceholder("Поиск по базе").fill("MO-001");
  await p.locator("tbody a").first().click();
  await click("Аналоги");
  await p.locator(".match").first().waitFor();
  await check("analogs");
  await click("Исследование");
  await fill(
    "Текст объявления",
    "Продаётся двухкомнатная квартира, общая площадь 45,7 м², 4 200 000 ₽",
  );
  await click("Разобрать локально");
  await p.waitForFunction(() =>
    [...document.querySelectorAll("textarea")].at(-1).value.includes("4200000"),
  );
  await click("Сохранить наблюдение");
  await see("Сохранено в истории");
  await click("Объявление");
  await click("Создать по шаблону");
  await see("Шаблон ·");
  await see("Нужна настройка");
  await click("Сохранить текст");
  await see("Сохранено в истории");
  await click("История");
  await see("Шаблон · Универсальное");
  console.log(
    "duplicates, filter, comparison, Excel, analytics, research, draft",
  );
  await click("Фотостудия");
  const photo = await p.evaluate(() => {
    let c = document.createElement("canvas");
    c.width = 640;
    c.height = 480;
    let ctx = c.getContext("2d");
    ctx.fillStyle = "#45916a";
    ctx.fillRect(0, 0, 640, 480);
    return c.toDataURL().split(",")[1];
  });
  await input.setInputFiles({
    name: "sample.png",
    mimeType: "image/png",
    buffer: Buffer.from(photo, "base64"),
  });
  await click("Сохранить копию");
  await see("Скачать результат");
  await click("Развернуть");
  await p.getByLabel("Закрыть").click();
  await click("Карточка");
  assert.equal((await file("Скачать")).subarray(0, 4).toString(), "%PDF");
  await click("К списку");
  await click("Новый объект");
  await fill("Город", "Коломна");
  await fill("Общая площадь", "41,2");
  await fill("Название", "Проверка");
  await click("Сохранить объект");
  await click("Редактировать");
  await fill("Название", "Проверка правки");
  await click("Сохранить объект");
  await see("Проверка правки");
  await click("К списку");
  await p.locator("tbody input").first().check();
  await click("В архив");
  await click("Архив");
  await see("Проверка правки");
  await p.locator("tbody input").first().check();
  await click("Восстановить");
  await see("Архив пуст");
  await stop();
  await start();
  await p.goto(url + "#items");
  await p.reload();
  await see("Проверка правки");
  await p.locator("tbody input").first().check();
  p.once("dialog", (d) => d.accept());
  await click("Удалить");
  await p.waitForFunction(
    () => document.querySelectorAll("tbody tr").length === 25,
  );
  for (const width of [1280, 390]) {
    await p.setViewportSize({ width, height: 800 });
    await check("objects-" + width);
    await p.goto(url + "#analytics");
    await p.locator(".metrics").waitFor();
    await check("stats-" + width);
    await p.goto(url + "#items");
    await p.locator("tbody").waitFor();
  }
  console.log("photo, PDF, CRUD, restart, archive, widths", errors);
  assert.deepEqual(errors, []);
}
main()
  .catch((e) => {
    console.error(e.message.slice(0, 500), e.stack?.slice(-250));
    process.exitCode = 1;
  })
  .finally(async () => {
    if (b) await b.close();
    await stop();
    fs.rmSync(tmp, { recursive: true, force: true });
  });
