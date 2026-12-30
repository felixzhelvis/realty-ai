import { createRoot } from "react-dom/client";
import { useEffect, useState } from "react";
import {
  House,
  Archive,
  ChartNoAxesCombined,
  Wallet,
  Table2,
  LayoutGrid,
  Plus,
  Upload,
  Search,
  SlidersHorizontal,
  Settings2,
  X,
  Building2,
  Menu,
} from "lucide-react";
import {
  Context,
  useStore,
  Modal,
  Export,
  Import,
  Select,
  type Item,
  type Obj,
  api,
  num,
  money,
  route,
} from "./base";
import { Work, Providers } from "./work";
import "@fontsource-variable/manrope";
import "@fontsource-variable/inter";
import "./style.css";

const kinds = ["Квартира", "Студия", "Дом", "Участок", "Коммерция"],
  deals = ["Продажа", "Аренда"];
const options: Obj = { kind: kinds, deal: deals };
function Editor({ initial, close }: { initial: Obj; close: () => void }) {
  const { labels, note, reload } = useStore(),
    [d, set] = useState<Obj>({
      kind: kinds[0],
      deal: deals[0],
      status: "В работе",
      ...initial,
    }),
    [error, E] = useState(""),
    [busy, B] = useState(false);
  return (
    <Modal title={d.id ? "Редактировать объект" : "Новый объект"} close={close}>
      <form
        className="stack"
        onSubmit={async (e) => {
          e.preventDefault();
          B(true);
          try {
            const id = await api("items", d);
            await reload();
            close();
            route("object/" + id);
            note("Карточка сохранена");
          } catch (e: any) {
            E(e.message);
          } finally {
            B(false);
          }
        }}
      >
        <p>
          Обязательны тип, сделка, город и общая площадь в м². Аренду указывайте
          за месяц.
        </p>
        <div className="fields">
          {Object.entries(labels)
            .filter(([k]) => k !== "uid")
            .map(([k, l]) => {
              const update = (v: string) => set({ ...d, [k]: v });
              if (options[k])
                return (
                  <Select
                    key={k}
                    label={l}
                    value={d[k]}
                    options={Array.from(new Set<string>([...options[k], d[k]]))}
                    change={update}
                  />
                );
              return (
                <label key={k}>
                  {l}
                  {["description", "extra", "infra"].includes(k) ? (
                    <textarea
                      rows={3}
                      value={d[k] ?? ""}
                      onChange={(e) => update(e.target.value)}
                    />
                  ) : (
                    <input
                      required={["city", "area"].includes(k)}
                      type={k === "added" ? "date" : "text"}
                      value={d[k] ?? ""}
                      onChange={(e) => update(e.target.value)}
                    />
                  )}
                </label>
              );
            })}
        </div>
        <footer>
          {error && <p role="alert">{error}</p>}
          <button disabled={busy} className="primary">
            Сохранить объект
          </button>
        </footer>
      </form>
    </Modal>
  );
}
function Charts({
  allTypes,
  rows,
  filter,
}: {
  allTypes: Item[];
  rows: Item[];
  filter: (k: string, v: string) => void;
}) {
  const { labels } = useStore();
  const [data, set] = useState<Obj>();
  useEffect(() => {
    let on = true;
    set(undefined);
    if (rows.length)
      api("stats", { ids: rows.map((x) => x.id) })
        .then((r) => {
          if (on) set(r);
        })
        .catch(() => {});
    return () => {
      on = false;
    };
  }, [JSON.stringify(rows.map((x) => [x.id, x.version]))]);
  return (
    <div className="stack">
      <p>
        Объектов в выборке — {rows.length}. Показатели не отражают весь рынок.
        Объекты без цены исключены из ценовых расчётов.
      </p>
      {data && (
        <div className="metrics">
          {[
            ["Средняя цена", data.price.mean],
            ["Медиана цены", data.price.median],
            ["Средняя за м²", data.rate.mean],
            ["Медиана за м²", data.rate.median],
            ["Минимум", data.price.min],
            ["Максимум", data.price.max],
          ].map(([l, v]) => (
            <article key={l}>
              <small>{l}</small>
              <b>{money(v)}</b>
            </article>
          ))}
        </div>
      )}
      {rows.length > 0 && (
        <div className="charts">
          {["kind", "district", "rooms", "band"].map((k) => {
            const m = new Map<string, number>();
            const sample = k === "kind" ? allTypes : rows;
            sample.forEach((x) => {
              const val =
                k === "band" ? band(x) : String(x[k] ?? "") || "Не указано";
              m.set(val, (m.get(val) || 0) + 1);
            });
            return (
              <article key={k}>
                <h3>
                  {k === "kind"
                    ? "Все типы при этой сделке"
                    : labels[k] || "Ценовые диапазоны"}
                </h3>
                {Array.from(m)
                  .sort((a, b) => b[1] - a[1])
                  .map(([v, n]) => (
                    <button
                      key={v}
                      className="bar"
                      onClick={() => filter(k, v)}
                    >
                      <span>{v}</span>
                      <i style={{ width: (100 * n) / sample.length + "%" }} />
                      <b>{n}</b>
                    </button>
                  ))}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
function band(x: Item) {
  const a = x.deal === "Аренда" ? 50000 : 2500000;
  return x.price
    ? num(Math.floor(x.price / a) * a) +
        " – " +
        num((Math.floor(x.price / a) + 1) * a) +
        " ₽"
    : "Не указано";
}
function Portfolio({
  section,
  edit,
  upload,
}: {
  section: string;
  edit: (x: Obj) => void;
  upload: () => void;
}) {
  const { items, photos, labels, note, reload } = useStore(),
    archive = section === "archive",
    analytics = section === "analytics";
  const pool = items.filter((x) => x.archived === archive);
  const counts = new Map<string, number>();
  if (analytics)
    for (const x of pool) {
      const k = JSON.stringify([x.kind, x.deal]);
      counts.set(k, (counts.get(k) || 0) + 1);
    }
  const [kind, deal] = JSON.parse(
    [...counts].sort((a, b) => b[1] - a[1])[0]?.[0] || '["Квартира","Продажа"]',
  );
  const initial = analytics ? { kind, deal } : {};
  const [f, F] = useState<Obj>(initial),
    [show, S] = useState(false),
    [grid, G] = useState(false),
    [ids, I] = useState<number[]>([]),
    [sort, Sort] = useState("id"),
    [page, P] = useState(0),
    [compare, C] = useState(false);
  const filter = (k: string, v: string) => {
    F({ ...f, [k]: v });
    P(0);
    I([]);
  };
  const options = (k: string) =>
    Array.from(
      new Set(pool.map((d) => String(d[k] ?? "") || "Не указано")),
    ).sort();
  const allTypes = pool
    .filter((x) =>
      Object.entries(f).every(
        ([k, v]) =>
          k === "kind" ||
          !v ||
          (k === "q"
            ? Object.values(x).join(" ").toLowerCase().includes(v.toLowerCase())
            : k.endsWith("Min") || k.endsWith("Max")
              ? x[k.slice(0, -3)] != null &&
                (k.endsWith("Min")
                  ? x[k.slice(0, -3)] >= +v
                  : x[k.slice(0, -3)] <= +v)
              : k === "band"
                ? band(x) === v
                : (String(x[k] ?? "") || "Не указано") === v),
      ),
    )
    .sort((a, b) =>
      sort === "title"
        ? a.title.localeCompare(b.title, "ru")
        : sort === "price"
          ? (a.price ?? Infinity) - (b.price ?? Infinity)
          : (b[sort] || 0) - (a[sort] || 0),
    );
  const rows = allTypes.filter((x) => !f.kind || x.kind === f.kind);
  const selected = rows.filter((x) => ids.includes(x.id)),
    all = rows.map((x) => x.id),
    current = rows.slice(page * 40, page * 40 + 40);
  const toggle = (x: Item) => (
    <input
      type="checkbox"
      aria-label={"Выбрать " + x.title}
      checked={ids.includes(x.id)}
      onChange={() =>
        I(ids.includes(x.id) ? ids.filter((i) => i !== x.id) : [...ids, x.id])
      }
    />
  );
  async function bulk(action: string) {
    if (
      action === "delete" &&
      !confirm(
        "Удалить выбранные объекты, материалы и фото безвозвратно? Количество: " +
          ids.length,
      )
    )
      return;
    try {
      await api("group/" + action, { ids });
      I([]);
      P(0);
      await reload();
      note("Изменения сохранены");
    } catch (e: any) {
      note(e.message);
    }
  }
  const reset = () => {
    F(initial);
    I([]);
    P(0);
  };
  const field = (k: string) => (
    <Select
      key={k}
      label={labels[k]}
      empty={analytics && ["deal", "kind"].includes(k) ? undefined : "Все"}
      value={f[k] || ""}
      options={options(k)}
      change={(v) => filter(k, v)}
    />
  );
  return (
    <>
      <header>
        <div>
          <h1>
            {analytics ? "Аналитика" : archive ? "Архив" : "Объекты"}{" "}
            <em>{rows.length}</em>
          </h1>
        </div>
        {!archive && !analytics && (
          <div className="row">
            <button onClick={upload}>
              <Upload />
              Импорт
            </button>
            <button className="primary" onClick={() => edit({})}>
              <Plus />
              Новый объект
            </button>
          </div>
        )}
      </header>
      {!pool.length ? (
        <article className="empty">
          <Building2 size={54} />
          <h2>{archive ? "Архив пуст" : "Начните с первого объекта"}</h2>
          <p>
            {archive
              ? "Здесь можно восстановить отложенные объекты."
              : "Добавьте карточку вручную или загрузите свою таблицу. Для проверки подойдёт файл examples/realty_examples.xlsx."}
          </p>
          {!archive && (
            <button className="primary" onClick={upload}>
              Загрузить Excel или CSV
            </button>
          )}
        </article>
      ) : (
        <>
          <section className="tools row">
            <div className="search">
              <Search />
              <input
                placeholder="Поиск по базе"
                value={f.q || ""}
                onChange={(e) => filter("q", e.target.value)}
              />
            </div>
            {field("kind")}
            {field("deal")}
            <button onClick={() => S(!show)} aria-pressed={show}>
              <SlidersHorizontal />
              Фильтры
            </button>
            <button onClick={reset}>Сбросить</button>
          </section>
          {show && (
            <article className="fields">
              {["city", "district", "status", "rooms"].map(field)}
              {["price", "area", "rate"].flatMap((k) =>
                ["Min", "Max"].map((m, i) => (
                  <label key={k + m}>
                    {labels[k] || "₽/м²"} {i ? "до" : "от"}
                    <input
                      type="number"
                      value={f[k + m] ?? ""}
                      onChange={(e) => filter(k + m, e.target.value)}
                    />
                  </label>
                )),
              )}
            </article>
          )}
          {f.band && (
            <button onClick={() => filter("band", "")}>{f.band} ×</button>
          )}
          {analytics ? (
            <Charts allTypes={allTypes} rows={rows} filter={filter} />
          ) : (
            <>
              <div className="toolbar row">
                <label className="row">
                  <input
                    aria-label="Выбрать все"
                    type="checkbox"
                    checked={!!rows.length && ids.length === rows.length}
                    onChange={() => I(ids.length === rows.length ? [] : all)}
                  />{" "}
                  {ids.length ? "Выбрано " + ids.length : "Все"}
                </label>
                {ids.length > 0 ? (
                  <>
                    <button
                      disabled={ids.length < 2 || ids.length > 12}
                      onClick={() => C(true)}
                    >
                      Сравнить
                    </button>
                    <button
                      onClick={() => bulk(archive ? "restore" : "archive")}
                    >
                      {archive ? "Восстановить" : "В архив"}
                    </button>
                    <button className="danger" onClick={() => bulk("delete")}>
                      Удалить
                    </button>
                  </>
                ) : (
                  <>
                    <select
                      aria-label="Сортировка"
                      value={sort}
                      onChange={(e) => Sort(e.target.value)}
                    >
                      <option value="id">Сначала новые</option>
                      <option value="price">Сначала дешевле</option>
                      <option value="area">Площадь ↓</option>
                      <option value="rate">Цена за м² ↓</option>
                      <option value="title">По названию</option>
                    </select>
                    <button
                      title={grid ? "Таблица" : "Карточки"}
                      onClick={() => G(!grid)}
                    >
                      {grid ? <Table2 /> : <LayoutGrid />}
                    </button>
                  </>
                )}
                <Export ids={ids.length ? ids : all} />
              </div>
              {!rows.length ? (
                <article>Ничего не найдено. Измените фильтры.</article>
              ) : grid ? (
                <div className="cards">
                  {current.map((x) => {
                    const p = photos.find(
                      (p) => p.item === x.id && !p.original,
                    );
                    return (
                      <article key={x.id}>
                        {p && <img src={"/api/photo/" + p.id} loading="lazy" />}
                        <div className="row">
                          {toggle(x)}
                          <a href={"#object/" + x.id}>{x.title}</a>
                        </div>
                        <p>
                          {x.city} · {x.area} м² · {x.deal}
                        </p>
                        <strong>{money(x.price)}</strong>
                      </article>
                    );
                  })}
                </div>
              ) : (
                <div className="scroll">
                  <table>
                    <thead>
                      <tr>
                        {[
                          "",
                          "Объект",
                          "Город",
                          "Сделка",
                          "Площадь",
                          "Стоимость",
                          "₽/м²",
                          "Статус",
                        ].map((h) => (
                          <th key={h}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {current.map((x) => (
                        <tr key={x.id}>
                          <td>{toggle(x)}</td>
                          <td>
                            <a href={"#object/" + x.id}>{x.title}</a>
                            <small>
                              {x.kind} · {x.uid}
                            </small>
                          </td>
                          <td>
                            {x.city}
                            <small>{x.district}</small>
                          </td>
                          <td>{x.deal}</td>
                          <td>{num(x.area)} м²</td>
                          <td>
                            <b>{money(x.price)}</b>
                            {x.deal === "Аренда" && <small>в месяц</small>}
                          </td>
                          <td>{num(x.rate)}</td>
                          <td>
                            <span className="badge">{x.status}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {rows.length > 40 && (
                <div className="row">
                  <button disabled={!page} onClick={() => P(page - 1)}>
                    Назад
                  </button>
                  {page + 1} / {Math.ceil(rows.length / 40)}
                  <button
                    disabled={(page + 1) * 40 >= rows.length}
                    onClick={() => P(page + 1)}
                  >
                    Далее
                  </button>
                </div>
              )}
              {compare && (
                <Modal title="Сравнение объектов" close={() => C(false)}>
                  <div className="stack">
                    <Export ids={ids} types={["compare", "xlsx"]} />
                    <div className="scroll">
                      <table>
                        <tbody>
                          {Object.entries({ ...labels, rate: "₽/м²" }).map(
                            ([k, l]) => (
                              <tr key={k}>
                                <th>{l}</th>
                                {selected.map((d) => (
                                  <td key={d.id}>{d[k] ?? "—"}</td>
                                ))}
                              </tr>
                            ),
                          )}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </Modal>
              )}
            </>
          )}
        </>
      )}
    </>
  );
}
const pages = [
  ["items", "Объекты", House],
  ["analytics", "Аналитика", ChartNoAxesCombined],
  ["archive", "Архив", Archive],
  ["expenses", "Расходы", Wallet],
  ["providers", "Подключения", Settings2],
] as const;
function App() {
  const [store, set] = useState<any>(),
    [msg, note] = useState(""),
    [path, H] = useState(location.hash.slice(1)),
    [editor, E] = useState<Obj>(),
    [upload, U] = useState(false),
    [menu, M] = useState(false);
  const reload = async () => set(await api("state"));
  useEffect(() => {
    reload().catch(() => note("Нет связи с локальным сервером"));
    window.onhashchange = () => {
      H(location.hash.slice(1));
      M(false);
      window.scrollTo(0, 0);
    };
  }, []);
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(() => note(""), 5500);
    return () => clearTimeout(t);
  }, [msg]);
  const [page = "items", id, tab] = path.split("/"),
    x = store?.items.find((x: Item) => x.id === +id);
  if (!store) return <main>{msg || "Открываем базу…"}</main>;
  return (
    <Context.Provider value={{ ...store, reload, note }}>
      <div className={"shell " + (menu ? "open" : "")}>
        <aside>
          <a className="brand" href="#items">
            <img src="/mark.svg" /> Realty <b>AI</b>
          </a>
          <small>Рабочее пространство</small>
          {pages.map(([key, title, Icon]) => (
            <a
              href={"#" + key}
              className={
                (page || "items") === key ||
                (page === "object" && key === "items")
                  ? "active"
                  : ""
              }
              key={key}
              onClick={() => M(false)}
            >
              <Icon />
              {title}
            </a>
          ))}
          <div className="local">
            <i />
            Локальная база
          </div>
        </aside>
        <main>
          <button className="mobile" onClick={() => M(!menu)}>
            {menu ? <X /> : <Menu />} Realty AI
          </button>
          {page === "object" && x ? (
            <Work key={id} x={x} tab={tab || "info"} edit={() => E(x)} />
          ) : ["providers", "expenses"].includes(page) ? (
            <Providers expenses={page === "expenses"} />
          ) : (
            <Portfolio
              key={page}
              section={page}
              edit={E}
              upload={() => U(true)}
            />
          )}
          {editor && <Editor initial={editor} close={() => E(undefined)} />}
          {upload && <Import close={() => U(false)} />}
          {msg && (
            <button className="toast" role="status" onClick={() => note("")}>
              {msg}
              <X />
            </button>
          )}
        </main>
      </div>
    </Context.Provider>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
