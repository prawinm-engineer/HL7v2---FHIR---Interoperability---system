// Hospital B patient lookup. Read the local mirror through the same origin.
async function search() {
  const name = document.getElementById("familyName").value.trim().toLowerCase();
  const container = document.getElementById("results");
  container.replaceChildren();
  try {
    let res = await fetch("/records");
    if (res.status === 401) {
      const key = prompt("API key");
      if (!key) return;
      res = await fetch("/records", {headers: {"X-API-Key": key}});
    }
    if (!res.ok) throw Error("Patient lookup failed (" + res.status + ")");
    const data = await res.json();
    for (const pt of data) {
      if (pt.resourceType !== "Patient") continue;
      const family = pt.name[0].family;
      if (!family.toLowerCase().includes(name)) continue;
      const row = document.createElement("div");
      const label = document.createElement("b");
      label.textContent = [family, ...(pt.name[0].given || [])].join(" ");
      row.append(label, " | DOB: " + (pt.birthDate || "—") + " | Gender: " + pt.gender);
      container.append(row);
    }
    if (!container.children.length) container.textContent = "No matching patients.";
  } catch (error) {
    container.textContent = error.message;
  }
}
