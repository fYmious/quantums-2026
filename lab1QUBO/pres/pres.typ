#import "@preview/diatypst:0.11.0": *
#show: slides.with(
  title: "Задача размещения сервисов",
  // subtitle: "...",
  date: "17 декабря 2026",
  authors: "Дощенников Никита",
  title-color: blue.darken(50%),
)

== Описание задачи

$
  r_"nm" = cases(
    0 ", " n = m,
    r_"same" ", zone"(n) = "zone"(m),
    r_"cross" ", zone"(n) != "zone"(m)
  ), space.quad y_n = cases(
    1", узел" n "активен",
    0", узел" n "не используется"
  )
$

$
  x_"s,n" = cases(
    1", сервис" s "размещен на узле" n,
    0", иначе"
  )
$

$
  C = underbrace(sum_n a_n y_n, C_"activation") + underbrace(sum_((s, t) in F) v_"st" sum_n sum_m r_"nm" x_"s,n" x_"t,m", C_"network")
$

$
  sum_(n in "Allowed"(s)) x_"s,n" = 1, space.quad sum_s "CPU"_s x_"s,n" lt.eq "CPU"_n, "RAM"
$

$
  sum_(s in g) sum_(n ":zone"(n) = z) x_"s,n" lt.eq 1, space.quad x_"s,n" lt.eq y_n
$


== Метод решения

$
  E = C_"target" + P_"one" + P_"activation" + P_"CPU" + P_"RAM" + P_"replica" \
  P_"one" = A sum_s (1 - sum_(n in "Allowed"(s)) x_"s,n")^2 \
  P_"activation" = A_"link" sum_s sum_n x_"s,n" (1 - y_n) \
  P_"CPU" = D_1 sum_n max(0, L_n^"CPU" - "CPU"_n)^2 \
  P_"RAM" = D_1 sum_n max(0, L_n^"RAM" - "RAM"_n)^2 \
  P_"replica" = D_3 sum_(g,z) vec(k_"g,z", 2)
$

$
  P = e^(-frac(Delta E, T)) \
  T = T_0 (frac(T_"end", T_0))^"frac" \
  "frac" = frac(t - t_"start", t_"duration")
$
