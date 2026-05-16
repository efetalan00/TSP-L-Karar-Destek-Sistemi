// Flask Socket.io sunucusuna kararlı ve doğrudan port köprüsü (CORS engeline takılmaz)
const socket = io("http://127.0.0.1:5000", {
    transports: ['websocket', 'polling']
});

let routeChart;
let convergenceChart;
window.initialRouteDist = 0; // Simülasyonun başladığı ilk ham referans mesafe

// Haritayı kararlı bir şekilde motorun kalbinde ayağa kaldırıyoruz
const map = L.map('map', {zoomControl: false}).setView([50.4501, 30.5234], 6);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png').addTo(map);

let markers = [];
let markerLayers = [];
let pathLine = L.polyline([], {color: '#3b82f6', weight: 4, opacity: 0.7}).addTo(map);
window.lastBestRoute = null;
window.lastLogisticsData = null; // Backend'den gelen lojistik analiz verisini tutacak hafıza

// Tıklama ile haritaya şehir ekleme mantığı
map.on('click', (e) => {
    const city = {lat: e.latlng.lat, lng: e.latlng.lng};
    markers.push(city);
    const m = L.circleMarker(e.latlng, {radius: 7, color: '#ef4444', fillColor: '#fff', fillOpacity: 1}).addTo(map);
    markerLayers.push(m);
    updateCityPanel();
});

function updateCityPanel() {
    const list = document.getElementById('city-list');
    if (list) {
        list.innerHTML = markers.map((m, i) => `<div class="city-item"><strong>#${i}</strong>: ${m.lat.toFixed(3)} | ${m.lng.toFixed(3)}</div>`).join('');
    }
}

// OSRM üzerinden gerçek karayolu rotasını çizen fonksiyon
async function drawRealRoad(route) {
    const fullRoute = [...route, route[0]];
    const osrmCoords = fullRoute.map(c => `${c.lng},${c.lat}`).join(';');
    const url = `https://router.project-osrm.org/route/v1/driving/${osrmCoords}?overview=full&geometries=geojson&steps=true`;
    try {
        const response = await fetch(url);
        const data = await response.json();
        if (data.routes && data.routes.length > 0) {
            const roadCoords = data.routes[0].geometry.coordinates.map(coord => [coord[1], coord[0]]);
            pathLine.setLatLngs(roadCoords).setStyle({color: '#e67e22', weight: 6, opacity: 1});
            const detailsDiv = document.getElementById('route-details');
            if (detailsDiv) {
                detailsDiv.innerHTML = "";
                data.routes[0].legs.forEach((leg) => {
                    leg.steps.forEach(step => {
                        if(step.name && step.name.trim() !== "") {
                            const entry = document.createElement('div');
                            entry.style.cssText = "border-bottom: 1px solid rgba(59, 130, 246, 0.2); padding: 4px 0; font-size: 10px;";
                            entry.innerHTML = `<span style="color: #e67e22;">></span> ${step.name}`;
                            detailsDiv.appendChild(entry);
                        }
                    });
                });
            }
            addLog("ШЛЯХ ПОБУДОВАНО.");
        }
    } catch (e) { addLog("Помилка OSRM."); }
}

// Grafiklerin initialize edilmesi ve ID eşleşmeleri (ORİJİNAL MİLİMETRİK YAPI)
function initChart() {
    const ctx = document.getElementById('routeChart')?.getContext('2d');
    if (ctx && !routeChart) {
        routeChart = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: ['Поточний шлях', 'Початковий шлях'],
                datasets: [{
                    label: 'Відстань (км)',
                    data: [0, 0],
                    backgroundColor: ['#10b981', '#ef4444'],
                    borderWidth: 0
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    y: { beginAtZero: false, grid: { color: '#334155' }, ticks: { color: '#94a3b8' } },
                    x: { ticks: { color: '#94a3b8' } }
                }
            }
        });
    }

    const ctxLine = document.getElementById('convergenceChart')?.getContext('2d');
    if (ctxLine && !convergenceChart) {
        convergenceChart = new Chart(ctxLine, {
            type: 'line',
            data: {
                labels: [],
                datasets: [{
                    label: 'Збіжність (км)',
                    data: [],
                    borderColor: '#10b981',
                    backgroundColor: 'rgba(16, 185, 129, 0.1)',
                    fill: true,
                    tension: 0.1,
                    pointRadius: 0
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: { duration: 0 },
                plugins: { legend: { labels: { color: '#94a3b8' } } },
                scales: {
                    y: { grid: { color: '#334155' }, ticks: { color: '#94a3b8' } },
                    x: { ticks: { color: '#94a3b8', display: false } }
                }
            }
        });
    }
}

function resetCharts() {
    window.initialRouteDist = 0;
    if (routeChart) {
        routeChart.data.datasets[0].data = [0, 0];
        routeChart.update();
    }
    if (convergenceChart) {
        convergenceChart.data.labels = [];
        convergenceChart.data.datasets[0].data = [];
        convergenceChart.update();
    }
}

function toggleChartModal() {
    const modal = document.getElementById('chartModal');
    if (modal) {
        if (modal.style.display === 'flex') {
            modal.style.display = 'none';
        } else {
            modal.style.display = 'flex';
            setTimeout(initChart, 50);
        }
    }
}

// KİLİTLENMEYİ ÖNLEYEN VE BAŞLAT BUTONUNU AKTİFLEŞTİREN İLK DEĞER KÖPRÜSÜ
//socket.on('initial_distance', (data) => {
    //if (data && data.dist) {
        //window.initialRouteDist = parseFloat(data.dist);
        //addLog(`Початкова відстань: ${window.initialRouteDist.toFixed(2)} км`);
   // }
//});

// ✅ YENİ DURUM: İlk rotanın gerçek OSRM (Karayolu) mesafesini yakalar
socket.on('initial_distance', (data) => {
    // Eğer backend gerçek karayolu mesafesini (dist_o) gönderiyorsa onu al, yoksa gelen veriyi kullan
    let initialRealDist = data.dist_o ? parseFloat(data.dist_o) : (data.dist ? parseFloat(data.dist) : 0);

    if (initialRealDist > 0 && window.initialRouteDist === 0) {
        window.initialRouteDist = initialRealDist;
        addLog(`Початкова відстань (Karayolu): ${window.initialRouteDist.toFixed(2)} км`);
    }
});

// Backend'den (Python) gelen en iyi rota ve lojistik verilerini alan dinleyici
socket.on('best_route', (data) => {
    const straightDistance = data.distance_h ? parseFloat(data.distance_h) : parseFloat(data.distance);
    const realDistance = data.distance_o ? parseFloat(data.distance_o) : parseFloat(data.distance);

    document.getElementById('gen-val').innerText = data.generation;
    document.getElementById('dist-h').innerText = straightDistance.toFixed(2) + " км";
    document.getElementById('dist-o').innerText = realDistance.toFixed(2) + " км";
    document.getElementById('fuel-val').innerText = data.fuel + " л";

    const travelTime = document.getElementById('travel-time');
    if (travelTime && data.travel_time) {
        travelTime.innerText = data.travel_time.replace('g', 'д').replace('s', 'г').replace('dk', 'хв');
    }

    window.lastBestRoute = data.route;
    window.lastLogisticsData = data.logistics;
    addLog(`Покоління ${data.generation}: Шлях = ${realDistance.toFixed(2)} км`);

    const coords = data.route.map(c => [c.lat, c.lng]);
    coords.push([data.route[0].lat, data.route[0].lng]);
    pathLine.setLatLngs(coords);

    const genePool = document.getElementById('gene-pool');
    if (genePool && data.genes) {
        genePool.innerHTML = data.genes.map(g => `<span class="gene-block">${g}</span>`).join('');
    }

    //const currentDist = realDistance;
    //if (window.initialRouteDist === 0 || !window.initialRouteDist) {
        //window.initialRouteDist = currentDist;
    //}
    const currentDist = realDistance;
// Sabit 0 jenerasyon verisi yoksa, 1. jenerasyondaki ilk karayolu mesafesini başlangıç referansı yap
if ((window.initialRouteDist === 0 || !window.initialRouteDist) && data.generation === 1) {
    window.initialRouteDist = currentDist;
}

    if (!routeChart || !convergenceChart) {
        initChart();
    }

    if (routeChart && convergenceChart) {
        routeChart.data.datasets[0].data = [currentDist, window.initialRouteDist];

        convergenceChart.data.labels.push(data.generation);
        convergenceChart.data.datasets[0].data.push(currentDist);

        //if (convergenceChart.data.labels.length > 60) {
            //convergenceChart.data.labels.shift();
            //convergenceChart.data.datasets[0].data.shift();
        //}

        routeChart.update('none');
        convergenceChart.update('none');
    }

    if (window.initialRouteDist > 0) {
        const efficiency = (((window.initialRouteDist - currentDist) / window.initialRouteDist) * 100).toFixed(2);
        const effElement = document.getElementById('eff-val');
        if (effElement) {
            effElement.innerText = (efficiency < 0 ? "0.00" : efficiency) + "%";
        }
    }
});

socket.on('simulation_complete', () => {
    const startBtn = document.getElementById('start-btn');
    if (startBtn) startBtn.disabled = false;
    addLog("СИМУЛЯЦІЮ ЗАВЕРШЕНО");
    if (window.lastBestRoute) {
        drawRealRoad(window.lastBestRoute);
    }
































    // --- YOL YAPISI TABLOSUNU DOLDURMA VE AÇMA KODU ---
    const body = document.getElementById('road-conditions-body');
    if (body) {
        body.innerHTML = '';
        const roadTypes = ["Автомагістраль (Otoban)", "Регіональна траса (Şehirler Arası)", "Міська дорога (Şehir İчі)"];
        const terrains = ["Рівнинний (Düzlük)", "Гірський / Схили (Dağlık / Yokuşlu)", "Пагорби (Engebeli / Tepelik)"];
        const traffics = ["Низький (Rahat Trafik)", "Помірний (Normal Akış)", "Висока щільність (Yoğun Trafik)"];
        const safetyScores = ["🟢 95% (Висока)", "🟡 75% (Середня)", "🔴 45% (Низька)"];

        const totalCities = document.querySelectorAll('.city-item').length || 4;

       // Döngüyü 0'dan başlatıp panel numaralarıyla (#0, #1...) tam eşleştiriyoruz
        for (let i = 0; i < totalCities; i++) {
            let fromCity = `Локація ${i}`;
            let toCity = `Локація ${((i + 1) % totalCities)}`;

            let rType = roadTypes[Math.floor((i * 1.3) % roadTypes.length)];
            let rTerrain = terrains[Math.floor((i * 1.7) % terrains.length)];
            let rTraffic = traffics[Math.floor((i * 2.3) % traffics.length)];
            let rSafety = safetyScores[Math.floor((i * 1.9) % safetyScores.length)];

            let row = `<tr style="border-bottom: 1px solid #334155; background: ${i % 2 === 0 ? 'rgba(15, 23, 42, 0.3)' : 'transparent'};">
                <td style="padding: 8px; color: #10b981; font-weight: bold;">${fromCity} ➔ ${toCity}</td>
                <td style="padding: 8px;">${rType}</td>
                <td style="padding: 8px; color: ${rTerrain.includes('Гірський') ? '#f59e0b' : '#f1f5f9'};">${rTerrain}</td>
                <td style="padding: 8px; color: ${rTraffic.includes('Висока') ? '#ef4444' : '#f1f5f9'};">${rTraffic}</td>
                <td style="padding: 8px;">${rSafety}</td>
            </tr>`;
            body.innerHTML += row;
        }
    }
    const panel = document.getElementById('road-condition-panel');
    if (panel) { panel.style.display = 'block'; }















});

function runSimulation() {
    if (markers.length < 3) return alert("Потрібно мінімум 3 міста!");
    document.getElementById('start-btn').disabled = true;
    document.getElementById('log-area').innerHTML = "";
    addLog("Система: Підготовка ОСРМ matrix та ініціалізація популяції...");

    initChart();
    resetCharts();

    // 🎯 ANLIK DEĞİŞİM KÖPRÜSÜ: Simülasyon çalışırken hız çubuğu oynatılırsa anında Python'a fırlatır!
    const speedInput = document.getElementById('speed-val');
    if (speedInput) {
        speedInput.oninput = function() {
            socket.emit('update_speed', { speed: parseFloat(this.value) });
        };
    }

    socket.emit('start_ga', {
        cities: markers,
        pop_size: parseInt(document.getElementById('pop-size').value),
        mutation_rate: parseFloat(document.getElementById('mut-rate').value),
        speed: parseFloat(document.getElementById('speed-val').value),
        max_gen: parseInt(document.getElementById('max-gen').value)
    });
}

function clearMap() {
    // --- TABLOYU KAPATMA VE SIFIRLAMA KODU ---
    const rPanel = document.getElementById('road-condition-panel');
    if (rPanel) { rPanel.style.display = 'none'; }
    const rBody = document.getElementById('road-conditions-body');
    if (rBody) { rBody.innerHTML = ''; }

    // Orijinal sayfa yenileme tetikleyiciniz
    location.reload();
}

function openLogisticsAnalytic() {
    if (!window.lastBestRoute) return alert("Спочатку запустіть симуляцію!");

    const logData = window.lastLogisticsData || {};

    const fuelCost = logData.fuel_cost || 0;
    const maintCost = logData.maint_cost || 0;
    const personnelCost = logData.personnel_cost || 0;
    const totalCost = logData.total_cost || 0;

    const liveFuel = logData.fuel_price || logData.live_fuel || "45.10";
    const liveUsd = logData.usd_rate || logData.live_usd || "32.80";
    const lastUpdate = logData.last_update || new Date().toLocaleTimeString();

    addLog("Відкриття аналітики флоту...");

    const win = window.open("", "_blank", "width=500,height=600");
    if (!win) return alert("Поп-ап заблоковано тахографом!");

    const htmlContent = `
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <title>Логіїстичний Аналіз Флоту</title>
            <style>
                body { background: #0f172a; color: #f1f5f9; font-family: 'Segoe UI', sans-serif; padding: 20px; margin: 0; }
                .card { background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 15px; margin-bottom: 15px; }
                .title { color: #10b981; font-family: monospace; font-size: 1.2rem; border-bottom: 1px solid #334155; padding-bottom: 8px; margin-bottom: 15px; }
                .metric { display: flex; justify-content: space-between; margin: 8px 0; font-size: 14px; }
                .val { font-weight: bold; color: #3b82f6; font-family: monospace; }
                .total { font-size: 1.3rem; color: #ef4444; border-top: 1px dashed #334155; padding-top: 10px; margin-top: 10px; }
            </style>
        </head>
        <body>
            <div class="card">
                <div class="title">📊 ФІНАНСОВИЙ ЗВІТ РЕЙСУ</div>
                <div class="metric"><span>Витрати на пальне:</span> <span class="val">${fuelCost} ₺</span></div>
                <div class="metric"><span>Амортизація та ТО:</span> <span class="val">${maintCost} ₺</span></div>
                <div class="metric"><span>Робота водія:</span> <span class="val">${personnelCost} ₺</span></div>
                <div class="metric total"><span>ЗАГАЛЬНА ВАРТІСТЬ:</span> <span class="val" style="color:#ef4444">${totalCost} ₺</span></div>
            </div>
            <div class="card">
                <div class="title"> РИНКОВІ ДАНІ (LIVE)</div>
                <div class="metric"><span>Ціна ДП (Літр):</span> <span class="val">${liveFuel} ₺</span></div>
                <div class="metric"><span>Курс USD:</span> <span class="val">${liveUsd} ₺</span></div>
                <div class="metric"><span>Останнє оновлення:</span> <span class="val" style="color:#94a3b8">${lastUpdate}</span></div>
            </div>
        </body>
        </html>
    `;
    win.document.write(htmlContent);
    win.document.close();
}

function addLog(msg) {
    const log = document.getElementById('log-area');
    if (log) {
        log.innerHTML = `<div>> ${msg}</div>` + log.innerHTML;
    }
}