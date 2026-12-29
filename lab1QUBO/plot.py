import matplotlib.pyplot as plt

d3 = [20000, 50000, 100000, 200000, 400000]
d3_medium = [7895, 7835, 7835, 7937, 7919]
d3_large = [17547, 17349, 17441, 17309, 17351]

d = [500, 1000, 2000, 4000, 8000]
d_medium = [7808, 8163, 7928, 7916, 7835]
d_large = [17392, 17691, 17349, 17400, 17351]


def plot_experiment(x, medium, large, title, xlabel, filename):
    plt.figure(figsize=(9, 5))

    plt.plot(x, medium, marker="o", linewidth=2, label="Medium")
    plt.plot(x, large, marker="s", linewidth=2, label="Large")

    plt.xscale("log")
    plt.xlabel(xlabel)
    plt.ylabel("Solution cost")
    plt.title(title)
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()

    plt.savefig(filename, dpi=200)
    plt.show()


plot_experiment(
    d3, d3_medium, d3_large,
    "Effect of D3 penalty",
    "D3",
    "d3_experiment.png"
)

plot_experiment(
    d, d_medium, d_large,
    "Effect of D1 = D2 penalties",
    "D1 = D2",
    "d1_d2_experiment.png"
)
