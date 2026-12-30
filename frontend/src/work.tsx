import { useState } from "react";
import { ArrowLeft, Copy, Download, Maximize2 } from "lucide-react";
import {
  api,
  num,
  money,
  useStore,
  useData,
  Modal,
  Export,
  Select,
  download,
  type Item,
  type Obj,
} from "./base";
function Provider({
  x,
  task,
  prompt,
  photo,
  done,
}: {
  x: Item;
  task: string;
  prompt: string;
  photo?: number;
  done: (v: any) => void;
}) {
  const { providers, note, reload } = useStore(),
    options = Object.keys(providers).filter((p) => providers[p].task === task);
  const [name, N] = useState(
      options.find((n) => providers[n].enabled) || options[0],
    ),
    [busy, B] = useState(false);
  const cfg = providers[name];
  async function send() {
    if (
      !confirm(
        name +
          " · " +
          cfg.model +
          ". Возможны расходы. Отправить " +
          (task === "image"
            ? "снимок и описание"
            : task === "search"
              ? "город, тип, сделку, комнаты и диапазон площади"
              : "текст и пожелания") +
          " провайдеру?",
      )
    )
      return;
    B(true);
    try {
      const res = await api("invoke/" + x.id, {
        name,
        prompt,
        photo,
        confirmed: true,
      });
      done(res);
    } catch (e: any) {
      note(e.message);
    } finally {
      await reload();
      B(false);
    }
  }
  return (
    <article className="stack">
      <div className="row">
        <Select label="Провайдер" options={options} value={name} change={N} />
        <span>{cfg.model}</span>
        <button
          disabled={
            busy ||
            !cfg.enabled ||
            (task === "image" && !photo) ||
            (task === "text" && !prompt.trim())
          }
          onClick={send}
        >
          {busy
            ? "Выполняется…"
            : task === "image"
              ? "Создать ИИ-концепцию"
              : task === "text"
                ? "Переписать с ИИ"
                : "Найти в интернете"}
        </button>
      </div>
      {!cfg.enabled ? (
        <p>
          {!cfg.ready
            ? "Нужна настройка " + cfg.key
            : "Внешние запросы выключены"}
          . <a href="#providers">Подключения →</a>
        </p>
      ) : (
        <small>
          Один запрос после подтверждения. Не передавайте контакты и
          конфиденциальные данные.
        </small>
      )}
    </article>
  );
}
function Ads({
  x,
  history,
  save,
  changed,
}: {
  x: Item;
  history: Obj[];
  save: (l: string, b: string) => void;
  changed: () => void;
}) {
  const [cfg, set] = useState<Obj>({
    channel: "Универсальное",
    style: "Описание",
    length: "Стандартный",
    tone: "Нейтральный",
    audience: "Все",
    emoji: false,
    cta: true,
    wish: "",
  });
  function update(k: string, v: any) {
    set({ ...cfg, [k]: v });
  }
  function make() {
    const short = cfg.length === "Короткий",
      sale = x.deal === "Продажа";
    const f = [
      x.rooms != null && x.rooms > 0 && x.rooms + " комн.",
      num(x.area) + " м²",
      x.floor != null && "этаж " + x.floor + (x.floors ? "/" + x.floors : ""),
      x.price && money(x.price) + (sale ? "" : " в месяц"),
    ].filter(Boolean);
    const place = [x.city, x.district, x.street, x.house]
      .filter(Boolean)
      .join(", ");
    const head =
      cfg.channel === "Telegram"
        ? x.kind + " · " + x.city
        : cfg.channel === "ВКонтакте"
          ? x.title
          : cfg.channel === "ЦИАН"
            ? x.kind + ", " + num(x.area) + " м²"
            : cfg.channel === "Авито"
              ? x.kind + " · " + x.deal
              : cfg.channel === "Сайт агентства"
                ? x.title + " / " + x.city
                : x.deal + " · " + x.kind;
    const lines = [
      (cfg.emoji ? "🏠 " : "") + head,
      place,
      ...(cfg.style === "Список" ? f.map((a) => "• " + a) : [f.join(" · ")]),
      !short && x.repair && "Состояние — " + x.repair,
      !short && x.description,
      cfg.length === "Подробный" && x.infra && "Инфраструктура — " + x.infra,
      cfg.length === "Подробный" && x.extra,
      cfg.cta &&
        (cfg.tone === "Деловой"
          ? "Свяжитесь для согласования просмотра."
          : cfg.tone === "Дружелюбный"
            ? "Напишите, обсудим детали!"
            : "Уточните условия и время просмотра."),
    ];
    return lines.filter(Boolean).join("\n");
  }
  const [text, T] = useState(""),
    [origin, O] = useState("Ручной текст"),
    [prev, V] = useState("");
  const { note } = useStore();
  function apply(t: string, o: string) {
    V(text);
    T(t);
    O(o);
  }
  return (
    <div className="stack">
      <article className="stack">
        <div className="fields">
          {Object.entries({
            channel: [
              "Канал",
              "Универсальное",
              "ЦИАН",
              "Авито",
              "Telegram",
              "ВКонтакте",
              "Сайт агентства",
            ],
            style: ["Стиль", "Описание", "Список"],
            length: ["Объём", "Стандартный", "Короткий", "Подробный"],
            tone: ["Тон", "Нейтральный", "Деловой", "Дружелюбный"],
            audience: [
              "Аудитория для ИИ",
              "Все",
              "Покупатели",
              "Арендаторы",
              "Инвесторы",
            ],
          }).map(([k, [l, ...opts]]) => (
            <Select
              key={k}
              label={l}
              value={cfg[k]}
              options={opts}
              change={(v) => update(k, v)}
            />
          ))}
          <label>
            Пожелания для ИИ
            <input
              value={cfg.wish}
              onChange={(e) => update("wish", e.target.value)}
            />
          </label>
        </div>
        <div className="row">
          {["emoji", "cta"].map((k, i) => (
            <label className="row" key={k}>
              <input
                type="checkbox"
                checked={cfg[k]}
                onChange={() => update(k, !cfg[k])}
              />
              {i ? "Призыв к действию" : "Эмодзи"}
            </label>
          ))}
          <button className="primary" onClick={() => apply(make(), "Шаблон")}>
            Создать по шаблону
          </button>
        </div>
      </article>
      <div className="charts">
        <article className="stack">
          <h3>
            {origin} · {text.length} знаков
          </h3>
          <textarea
            aria-label="Текст объявления"
            rows={10}
            value={text}
            onChange={(e) => T(e.target.value)}
          />
          <div className="row">
            <button
              disabled={!text.trim()}
              onClick={() => save(origin + " · " + cfg.channel, text)}
            >
              Сохранить текст
            </button>
            <button
              title="Копировать"
              onClick={() =>
                navigator.clipboard
                  .writeText(text)
                  .then(() => note("Скопировано"))
                  .catch(() => note("Нет доступа к буферу"))
              }
            >
              <Copy />
            </button>
            <button
              title="Скачать текст"
              onClick={() => download(new Blob([text]), "realty.txt")}
            >
              <Download />
            </button>
          </div>
        </article>
        <article className="stack">
          <h3>Сравнить с версией</h3>
          {history.map((h) => (
            <button key={h.id} onClick={() => V(h.body)}>
              {h.label} · {h.at.slice(0, 16)}
            </button>
          ))}
          <p className="pre">
            {prev || "Сохраните текст или создайте ещё один вариант."}
          </p>
          {prev && (
            <button onClick={() => apply(prev, "Редакция")}>
              Взять за основу
            </button>
          )}
        </article>
      </div>
      <Provider
        task="text"
        x={x}
        prompt={text ? JSON.stringify({ текст: text, настройки: cfg }) : ""}
        done={(s) => {
          apply(s, "ИИ · проверить факты");
          changed();
        }}
      />
    </div>
  );
}
function Research({
  x,
  save,
  changed,
}: {
  x: Item;
  save: (l: string, b: string) => void;
  changed: () => void;
}) {
  const [urls, U] = useState(""),
    [text, T] = useState(""),
    [body, B] = useState(""),
    [status, S] = useState("Введено вручную"),
    { note } = useStore();
  return (
    <div className="stack">
      <article className="stack">
        <h2>Проверка объявлений</h2>
        <p>
          Ссылки сопоставляются с импортированной базой. Незнакомые сайты не
          загружаются. Вставьте разрешённый текст одной карточки.
        </p>
        <div className="charts">
          <label>
            Ссылки по одной на строку
            <textarea
              rows={4}
              value={urls}
              onChange={(e) => U(e.target.value)}
            />
          </label>
          <label>
            Текст объявления
            <textarea
              rows={4}
              value={text}
              onChange={(e) => T(e.target.value)}
            />
          </label>
        </div>
        <button
          onClick={async () => {
            try {
              B(await api("sources/" + x.id, { urls, text }));
              S("Проверка источников");
            } catch (e: any) {
              note(e.message);
            }
          }}
        >
          Разобрать локально
        </button>
      </article>
      <h2>Веб-поиск</h2>
      <Provider
        task="search"
        x={x}
        prompt=""
        done={(s) => {
          B(s);
          S("Результаты поиска");
          changed();
        }}
      />
      <article className="stack">
        <label>
          Результаты и ручные наблюдения
          <textarea
            rows={8}
            value={body}
            onChange={(e) => {
              B(e.target.value);
              S("Правка пользователя");
            }}
            placeholder="Укажите источник, площадь, цену и дату проверки"
          />
        </label>
        <small>
          Проверяйте первоисточники. Сниппеты и ручные записи не включаются в
          статистику объектов.
        </small>
        <div className="row">
          <button
            className="primary"
            disabled={!body.trim()}
            onClick={() => save(status, body)}
          >
            Сохранить наблюдение
          </button>
          <button
            disabled={!body.trim()}
            onClick={() => {
              if (
                confirm(
                  "Вы сверили данные с первоисточником и указали его в тексте?",
                )
              )
                save("Подтверждено пользователем", body);
            }}
          >
            Подтвердить вручную
          </button>
          <Export ids={[x.id]} types={["research"]} />
        </div>
      </article>
    </div>
  );
}
function Photos({ x }: { x: Item }) {
  const { photos, note, reload } = useStore(),
    list = photos.filter((p) => p.item === x.id);
  const [id, I] = useState<number>(),
    [ed, E] = useState<number>(),
    [cut, C] = useState(50),
    [full, F] = useState(false),
    [params, S] = useState<Obj>({
      light: 100,
      auto: 65,
      contrast: 105,
      temperature: 0,
      width: 1600,
      quality: 88,
    }),
    [prompt, P] = useState("Светлая отделка");
  const origin = list.find((p) => p.id === id) || list.find((p) => !p.original),
    after =
      list.find((p) => p.id === ed && p.original === origin?.id) ||
      list.find((p) => p.original === origin?.id);
  const url = (p: Obj) => "/api/photo/" + p.id;
  const view = origin && (
    <div className="stack">
      <div className="pic">
        <img src={url(origin)} alt="Оригинал" />
        {after && (
          <img
            src={url(after)}
            alt={after.label}
            style={{ clipPath: "inset(0 0 0 " + cut + "%)" }}
          />
        )}
      </div>
      {after && (
        <label>
          Оригинал / {after.label}
          <input
            type="range"
            min="0"
            max="100"
            value={cut}
            onChange={(e) => C(+e.target.value)}
          />
        </label>
      )}
    </div>
  );
  return (
    <div className="stack">
      <label className="drop">
        Загрузить снимки · JPG, PNG или WebP до 12 МБ
        <input
          type="file"
          multiple
          accept="image/png,image/jpeg,image/webp"
          onChange={async (e) => {
            const files = Array.from(e.target.files || []);
            e.target.value = "";
            for (const file of files) {
              try {
                let fd = new FormData();
                fd.append("file", file);
                I(await api("photos/" + x.id, fd));
              } catch (e: any) {
                note(e.message);
              }
            }
            await reload();
          }}
        />
      </label>
      {origin && (
        <>
          <div className="row">
            {list.map((p) => (
              <button
                key={p.id}
                onClick={() => {
                  I(p.original || p.id);
                  E(p.id);
                }}
              >
                <img width={44} height={32} src={url(p)} alt="" />
                {p.label}
              </button>
            ))}
          </div>
          <div className="charts">
            <article className="stack">
              {view}
              <div className="row">
                <button onClick={() => F(true)}>
                  <Maximize2 />
                  Развернуть
                </button>
                <a href={url(origin)} download>
                  Оригинал
                </a>
                {after && (
                  <a href={url(after)} download>
                    Скачать результат
                  </a>
                )}
              </div>
            </article>
            <article className="stack">
              <h3>Локальная коррекция</h3>
              {(
                [
                  ["auto", "Автосвет", 0, 100],
                  ["light", "Яркость", 40, 160],
                  ["contrast", "Контраст", 40, 160],
                  ["temperature", "Баланс белого", -70, 70],
                  ["width", "Размер, пикс.", 300, 4500],
                  ["quality", "Качество JPEG", 30, 98],
                ] as const
              ).map(([k, l, min, max]) => (
                <label key={k}>
                  {l} · {params[k]}
                  <input
                    type="range"
                    min={min}
                    max={max}
                    value={params[k]}
                    onChange={(e) => S({ ...params, [k]: +e.target.value })}
                  />
                </label>
              ))}
              <button
                className="primary"
                onClick={async () => {
                  try {
                    E(await api("edit/" + origin.id, params));
                    await reload();
                  } catch (e: any) {
                    note(e.message);
                  }
                }}
              >
                Сохранить копию
              </button>
            </article>
          </div>
          {full && (
            <Modal title="Сравнение" close={() => F(false)}>
              {view}
            </Modal>
          )}
          <label>
            Визуализация ремонта или меблировки · не реальное состояние
            <input value={prompt} onChange={(e) => P(e.target.value)} />
          </label>
          <Provider
            task="image"
            x={x}
            prompt={prompt}
            photo={origin.id}
            done={E}
          />
        </>
      )}
    </div>
  );
}
export function Work({
  x,
  tab,
  edit,
}: {
  x: Item;
  tab: string;
  edit: () => void;
}) {
  const { labels, items, note } = useStore(),
    [version, V] = useState(0),
    d = useData("items/" + x.id, version + x.version);
  const changed = () => V((n) => n + 1);
  async function save(label: string, body: string) {
    try {
      await api(
        "material/" + x.id + "/" + (tab === "ads" ? "ad" : "research"),
        { label, body },
      );
      changed();
      note("Сохранено в истории");
    } catch (e: any) {
      note(e.message);
    }
  }
  if (!d) return <p>Открываем карточку…</p>;
  const similar = d.similar
    .map((s: Obj) => ({ ...s, x: items.find((a) => a.id === s.id) }))
    .filter((s: Obj) => s.x);
  return (
    <>
      <a href={x.archived ? "#archive" : "#items"}>
        <ArrowLeft /> К списку
      </a>
      <header>
        <div>
          <h1>{x.title}</h1>
          <p>
            {x.city} · {num(x.area)} м² · {money(x.price)} · {money(x.rate)}/м²
          </p>
        </div>
        <button onClick={edit}>Редактировать</button>
      </header>
      <nav>
        {Object.entries({
          info: "Карточка",
          similar: "Аналоги",
          research: "Исследование",
          ads: "Объявление",
          photos: "Фотостудия",
          history: "История",
        }).map(([k, l]) => (
          <a
            key={k}
            className={tab === k ? "active" : ""}
            href={"#object/" + x.id + "/" + k}
          >
            {l}
          </a>
        ))}
      </nav>
      {tab === "info" ? (
        <article className="stack">
          <header>
            <span className="badge">
              {x.source} · {x.status}
            </span>
            <Export ids={[x.id]} types={["card", "xlsx", "csv"]} />
          </header>
          <div className="fields">
            {Object.entries(labels).map(
              ([k, l]) =>
                x[k] !== null &&
                x[k] !== "" && (
                  <div key={k}>
                    <small>{l}</small>
                    {x[k]}
                  </div>
                ),
            )}
          </div>
        </article>
      ) : tab === "similar" ? (
        <article className="stack">
          <h2>Аналоги в базе</h2>
          <p>
            Одинаковые тип и сделка. Баллы за близость параметров из 100, без
            оценки вероятности и стоимости.
          </p>
          {similar.length ? (
            <>
              <Export
                ids={[x.id, ...similar.map((s: Obj) => s.id)]}
                types={["compare", "set"]}
              />
              {similar.map((s: Obj) => (
                <a className="match" key={s.id} href={"#object/" + s.id}>
                  <strong>{s.score}</strong>
                  <div>
                    {s.x.title}
                    <small>
                      {s.x.city} · {s.x.source} · {s.why.join(", ")}
                    </small>
                  </div>
                  <b>{money(s.x.price)}</b>
                </a>
              ))}
            </>
          ) : (
            <p>Похожих объектов пока нет.</p>
          )}
        </article>
      ) : tab === "ads" ? (
        <Ads
          x={x}
          history={d.history.filter((v: Obj) => v.kind === "ad")}
          save={save}
          changed={changed}
        />
      ) : tab === "photos" ? (
        <Photos x={x} />
      ) : tab === "research" ? (
        <Research x={x} save={save} changed={changed} />
      ) : (
        <div className="stack">
          {!d.history.length && <p>Нет сохранённых материалов.</p>}
          {d.history.map((h: Obj) => (
            <article key={h.id}>
              <small>
                {h.at.slice(0, 16)} · {h.label}
              </small>
              <p className="pre">{h.body}</p>
            </article>
          ))}
        </div>
      )}
    </>
  );
}
export function Providers({ expenses }: { expenses: boolean }) {
  const { ops, providers } = useStore();
  const [period, P] = useState("Месяц"),
    [provider, S] = useState("");
  const today = new Date().toLocaleDateString("sv-SE");
  const list = ops.filter(
      (o) =>
        (!provider || o.provider === provider) &&
        o.at.startsWith(
          today.slice(0, period === "День" ? 10 : period === "Месяц" ? 7 : 0),
        ),
    ),
    known = list.filter((o) => o.cost != null),
    total = known.reduce((s, o) => s + o.cost, 0);
  if (!expenses)
    return (
      <>
        <h1>Подключения</h1>
        <p>
          Все локальные инструменты доступны без ключей. Для внешних запросов
          укажите ключи в .env, задайте REALTY_ALLOW_API=1 и перезапустите
          приложение. Для Яндекса также нужен YANDEX_FOLDER_ID. Запросы могут
          быть платными.
        </p>
        <div className="charts">
          {Object.entries(providers).map(([n, p]) => (
            <article key={n}>
              <span className="badge">
                {p.enabled
                  ? "Подключено"
                  : p.ready
                    ? "Запросы выключены"
                    : "Не настроено"}
              </span>
              <h3>{n}</h3>
              <p>
                {
                  ({ text: "Текст", image: "Фото", search: "Поиск" } as Obj)[
                    p.task
                  ]
                }{" "}
                · {p.model}
              </p>
              <small>{p.key}</small>
            </article>
          ))}
        </div>
      </>
    );
  return (
    <>
      <h1>Расходы на API</h1>
      <div className="row">
        <Select
          label="Период"
          value={period}
          options={["День", "Месяц", "Всё время"]}
          change={P}
        />
        <Select
          label="Провайдер"
          value={provider}
          options={Object.keys(providers)}
          change={S}
          empty="Все"
        />
      </div>
      <div className="metrics">
        {[
          ["Запросы", list.length],
          ["Подтверждено", known.length ? money(total) : "—"],
          [
            "Средняя по известным",
            known.length ? money(total / known.length) : "—",
          ],
          ["Без суммы", list.length - known.length],
        ].map(([l, v]) => (
          <article key={l}>
            <small>{l}</small>
            <b>{v}</b>
          </article>
        ))}
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "Дата",
                "Провайдер",
                "Модель",
                "Задача",
                "Вход / выход",
                "мс",
                "Сумма",
                "Статус",
              ].map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {list.map((o) => (
              <tr key={o.id}>
                {[
                  o.at.slice(0, 16),
                  o.provider,
                  o.model,
                  ({ text: "Текст", image: "Фото", search: "Поиск" } as Obj)[
                    o.task
                  ],
                  num(o.input) + " / " + num(o.output),
                  num(o.ms),
                  money(o.cost),
                  o.status,
                ].map((v, i) => (
                  <td key={i}>{v}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {!list.length && <p>За период запросов нет.</p>}
      </div>
    </>
  );
}
