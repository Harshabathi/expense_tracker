// Draws the sample-data preview chart on the analytics page.
(function () {
    const chart = document.getElementById("analytics-chart");
    if (!chart) return;

    // Illustrative values only; not the user's spending.
    const months = [
        { label: "Jan", name: "January", amount: 960 },
        { label: "Feb", name: "February", amount: 1185 },
        { label: "Mar", name: "March", amount: 920 },
        { label: "Apr", name: "April", amount: 1510 },
        { label: "May", name: "May", amount: 1100 },
        { label: "Jun", name: "June", amount: 1284.5 },
    ];
    const axisMax = 1600;
    const bars = chart.querySelector(".chart-bars");

    months.forEach(function (month, index) {
        const column = document.createElement("div");
        column.className = "chart-column";
        if (index === months.length - 1) column.classList.add("chart-column--current");

        const bar = document.createElement("span");
        bar.className = "chart-bar";
        bar.style.height = (month.amount / axisMax) * 100 + "%";
        bar.title = month.name + ": ₹" + month.amount.toLocaleString("en-US");

        const label = document.createElement("span");
        label.className = "chart-month";
        label.textContent = month.label;

        column.append(bar, label);
        bars.append(column);
    });

    chart.setAttribute(
        "aria-label",
        "Sample monthly spending: " + months.map(function (month) {
            return month.name + " ₹" + month.amount.toLocaleString("en-US");
        }).join(", ")
    );
})();
