const map = L.map('map').setView([41.0082, 28.9784], 10); // İstanbul merkezli

// Karanlık Mod Tile Layer
L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
    attribution: '© OpenStreetMap contributors'
}).addTo(map);

let markers = [];
let routeLine = null;

// Haritaya tıklandığında şehir (nokta) ekleme
map.on('click', function(e) {
    const marker = L.circleMarker(e.latlng, {
        color: '#0abdc6',
        radius: 8,
        fillOpacity: 0.8
    }).addTo(map);
    
    markers.push({
        id: markers.length,
        lat: e.latlng.lat,
        lng: e.latlng.lng
    });
    
    addLog(`Şehir eklendi: ID ${markers.length - 1}`);
});

function addLog(msg) {
    const log = document.getElementById('terminal-log');
    const entry = document.createElement('div');
    entry.className = 'log-entry';
    entry.innerText = `> ${msg}`;
    log.prepend(entry);
}