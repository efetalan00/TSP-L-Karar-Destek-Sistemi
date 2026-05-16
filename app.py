import math, random, requests
from flask import Flask, render_template
from flask_socketio import SocketIO
current_ga_speed = 50.0
# Orijinal lojistik motorunu eksiksiz koruyoruz
from logistics_engine import LogisticsEngine

logistics_logic = LogisticsEngine()
#  DOSYA YAPINA ÖZEL AYAR: Klasör açmadan doğrudan ana dizini kullanmasını sağlıyoruz
app = Flask(__name__, template_folder='.', static_folder='.', static_url_path='')

# CORS ve Port çakışmalarını tamamen engellemek için parametreleri genişletiyoruz
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='gevent_uwsgi' if False else 'threading')


# Ana dizindeki index.html dosyasını doğrudan çağıran rota
@app.route('/')
def index():
    return render_template('index.html')


class GeneticAlgorithm:
    def __init__(self, cities, pop_size, mutation_rate, speed, max_gen=100):
        self.cities = cities
        self.pop_size = int(pop_size)
        self.base_mutation_rate = float(mutation_rate)  # Dinamik mutasyon için baz oran tutuluyor
        self.mutation_rate = float(mutation_rate)
        self.speed = float(speed)
        self.max_gen = int(max_gen)
        self.cache = {}
        self.cost_matrix = {}

    def create_cost_matrix(self):
        """
        %100 Gerçek Karayolu Verisi Kullanan Mesafe Motoru.
        OSRM API'sinin haritayı doğru algılaması için koordinat dizilimi milimetrik olarak düzeltildi.
        Kuş uçuşu (Haversine) yedek mekanizması doğruluğu bozmamak adına kaldırılmıştır.
        """
        size = len(self.cities)

        # 🎯 KRİTİK DÜZELTME: OSRM kesinlikle önce LON (Boylam), sonra LAT (Enlem) bekler.
        # Bu sıralama garanti altına alınarak OSRM'in yolu dünya haritasında doğru bulması sağlandı.
        coords_list = []
        for c in self.cities:
            lat = c.get('lat')
            lng = c.get('lng')
            coords_list.append(f"{lng},{lat}")

        coords = ";".join(coords_list)

        try:
            # annotations=distance,duration ile hem gerçek otoyol kilometresini hem de sürüş süresini çekiyoruz
            url = f"http://router.project-osrm.org/table/v1/driving/{coords}?annotations=distance,duration"
            response = requests.get(url, timeout=10).json()

            if response.get('code') == 'Ok':
                for i in range(size):
                    for j in range(size):
                        if i == j:
                            continue

                        # Metreyi kilometreye çeviriyoruz
                        actual_distance_km = response['distances'][i][j] / 1000
                        # Saniyeyi dakikaya çeviriyoruz
                        actual_duration_min = response['durations'][i][j] / 60

                        # Gerçek asimetrik yönlü anahtar: (kaynak_id, hedef_id)
                        self.cost_matrix[(i, j)] = {
                            'distance': actual_distance_km,
                            'duration': actual_duration_min
                        }
                print(f"🌍 BAŞARILI: {size} lokasyon için OSRM gerçek karayolu matrisini onayladı.")
            else:
                raise Exception(f"OSRM Geçersiz Koordinat Algıladı: {response.get('code')}")

        except Exception as e:
            # Gerçek veri kriteri: Bağlantı hatasında sahte veri üretmek yerine sistemi durduruyoruz
            print(f"❌ KRİTİK HATA: Gerçek karayolu verisi çekilemedi! Simülasyon iptal edildi. Hata: {e}")
            raise RuntimeError("Canlı karayolu mesafe matrisi oluşturulamadığı için TSP başlatılamadı.")

    def calculate_matrix_dist(self, individual, city_mapping):
        """Rotaların toplam gerçek mesafesini asimetrik matris üzerinden milimetrik hesaplar"""
        total_dist = 0
        size = len(individual)
        for i in range(size):
            c1_id = city_mapping[id(individual[i])]
            c2_id = city_mapping[id(individual[(i + 1) % size])]
            total_dist += self.cost_matrix[(c1_id, c2_id)]['distance']
        return total_dist

    def crossover(self, p1, p2):
        size = len(p1)
        start, end = sorted(random.sample(range(1, size), 2))
        child = [None] * size
        child[start:end] = p1[start:end]

        # Sabit DEPO koruması (0. eleman her zaman sabit kalır)
        child[0] = p1[0]

        p2_filtered = [item for item in p2 if item not in child]
        pointer = 0
        for i in range(size):
            if child[i] is None:
                child[i] = p2_filtered[pointer]
                pointer += 1
        return child

    def three_opt(self, route, city_mapping):
        """
        $O(N^3)$ Karmaşıklığında Gelişmiş 3-Opt Lokal Arama Optimizasyonu.
        Rotadaki 3 kenarı keserek olası 7 alternatif kombinasyonu matris üzerinden dener.
        Sonsuz döngüyü ve donmayı engelleyen max_iterations emniyet kemerine sahiptir.
        """
        n = len(route)
        # Turu tamamlayan son eleman (Depo geri dönüşü) listede varsa onu geçici olarak çıkarıyoruz
        if n > 1 and route[0] == route[-1]:
            working_route = route[:-1]
        else:
            working_route = route[:]

        num_cities = len(working_route)
        if num_cities < 6:
            return route  # 3 kesim yapabilmek için en az 6 şehir olmalıdır

        best_route = working_route[:]
        best_dist = self.calculate_matrix_dist(best_route, city_mapping)
        improved = True

        # Performans güvenlik sınırı (Kilitlenmeyi kesin önler)
        max_iterations = 20
        iteration = 0

        while improved and iteration < max_iterations:
            improved = False
            iteration += 1
            for i in range(1, num_cities - 4):
                for j in range(i + 2, num_cities - 2):
                    for k in range(j + 2, num_cities):
                        # 3 noktadan kesilen 4 bağımsız alt parça
                        A = best_route[:i]
                        B = best_route[i:j]
                        C = best_route[j:k]
                        D = best_route[k:]

                        # TSP literatüründeki 7 farklı kombinatoryal yeniden bağlanma senaryosu
                        options = [
                            A + B + C[::-1] + D,
                            A + B[::-1] + C + D,
                            A + B[::-1] + C[::-1] + D,
                            A + C + B + D,
                            A + C + B[::-1] + D,
                            A + C[::-1] + B + D,
                            A + C[::-1] + B[::-1] + D
                        ]

                        # En kısa mesafeyi veren kombinasyonu seçme
                        for opt in options:
                            opt_dist = self.calculate_matrix_dist(opt, city_mapping)
                            if opt_dist < best_dist:
                                best_route = opt
                                best_dist = opt_dist
                                improved = True
                                break
                    if improved: break
                if improved: break

        # Döngü bittiğinde korunan DEPO noktasını en başa zorla kilitliyoruz (TSP Kısıtı)
        if best_route[0] != working_route[0]:
            depot_index = best_route.index(working_route[0])
            best_route = best_route[depot_index:] + best_route[:depot_index]

        return best_route

    def run(self):
        size = len(self.cities)
        if size < 2:
            return

        # Şehir referans id eşleştirmesi
        city_mapping = {id(city): i for i, city in enumerate(self.cities)}

        self.create_cost_matrix()

        # İlk şehri DEPO/Başlangıç noktası olarak kilitliyoruz
        depot = self.cities[0]
        other_cities = self.cities[1:]

        pop = []
        for _ in range(self.pop_size):
            ind = [depot] + random.sample(other_cities, len(other_cities))
            pop.append(ind)

        # Simülasyonun en başındaki ilk ham rotanın mesafesini hesapla ve ön yüze gönder
        initial_best = min(pop, key=lambda x: self.calculate_matrix_dist(x, city_mapping))
        initial_dist = self.calculate_matrix_dist(initial_best, city_mapping)
        socketio.emit('initial_distance', {'dist': round(initial_dist, 2)})

        last_best_fitness = float('inf')
        stagnant_generations = 0

        # --- CANLI JENERASYON DÖNGÜSÜ ---
        for gen in range(self.max_gen):
            # 2-opt yerel arama optimizasyonu entegrasyonu (Yakınsama kalitesini artırır)
            for i in range(len(pop)):
                if random.random() < 0.1:
                    ind = pop[i]
                    idx1, idx2 = sorted(random.sample(range(1, len(ind)), 2))
                    new_ind = ind[:]
                    new_ind[idx1:idx2] = reversed(new_ind[idx1:idx2])
                    if self.calculate_matrix_dist(new_ind, city_mapping) < self.calculate_matrix_dist(ind, city_mapping):
                        pop[i] = new_ind

            pop = sorted(pop, key=lambda x: self.calculate_matrix_dist(x, city_mapping))
            best_individual = pop[0]
            current_best_dist = self.calculate_matrix_dist(best_individual, city_mapping)

            # Dinamik Mutasyon (Erken tıkanmayı engellemek için)
            if current_best_dist < last_best_fitness:
                last_best_fitness = current_best_dist
                stagnant_generations = 0
                self.mutation_rate = self.base_mutation_rate
            else:
                stagnant_generations += 1
                if stagnant_generations > 10:
                    self.mutation_rate = min(0.3, self.mutation_rate + 0.02)

            # --- MİLİMETRİK AKADEMİK DOĞRULAMA VE LOJİSTİK HESAPLAMA ---
            total_road_dist = 0
            total_road_duration_min = 0
            total_straight_dist = 0

            for i in range(len(best_individual)):
                c1 = best_individual[i]
                c2 = best_individual[(i + 1) % len(best_individual)]

                c1_id = city_mapping[id(c1)]
                c2_id = city_mapping[id(c2)]

                total_road_dist += self.cost_matrix[(c1_id, c2_id)]['distance']
                total_road_duration_min += self.cost_matrix[(c1_id, c2_id)]['duration']

                # Haversine kuş uçuşu hesabı
                R = 6371.0
                lat1, lon1 = math.radians(c1['lat']), math.radians(c1['lng'])
                lat2, lon2 = math.radians(c2['lat']), math.radians(c2['lng'])
                dlon = lon2 - lon1
                dlat = lat2 - lat1
                a = math.sin(dlat / 2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2)**2
                c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
                total_straight_dist += R * c

            # Tüketim formülleri
            total_fuel = (total_road_dist / 100) * 22

            # Zaman biçimlendirme
            hours_int = int(total_road_duration_min // 60)
            mins_int = int(total_road_duration_min % 60)
            time_str = f"{hours_int}s {mins_int}dk"

            log_analysis = logistics_logic.calculate_logistics(total_road_dist, total_fuel, total_road_duration_min)
            inefficiency = ((initial_dist - current_best_dist) / initial_dist) * 100 if initial_dist > 0 else 0

            # Arayüze anlık jenerasyon verilerini fırlat (Mermi Hızında)
            socketio.emit('best_route', {
                'generation': gen + 1,
                'distance': round(current_best_dist, 2),
                'distance_h': round(total_straight_dist, 2),
                'distance_o': round(total_road_dist, 2),
                'inefficiency': round(inefficiency, 1),
                'travel_time': time_str,
                'fuel': round(total_fuel, 2),
                'route': best_individual + [best_individual[0]],
                'genes': [city_mapping[id(city)] for city in best_individual] + [city_mapping[id(best_individual[0])]],
                'logistics': log_analysis
            })

            global current_ga_speed
            sleep_time = (101 - current_ga_speed) / 300
            socketio.sleep(max(0.001, sleep_time))

            next_gen = pop[:2]
            while len(next_gen) < self.pop_size:
                def tournament():
                    sub = random.sample(pop, 3)
                    return min(sub, key=lambda x: self.calculate_matrix_dist(x, city_mapping))

                p1 = tournament()
                p2 = tournament()
                child = self.crossover(p1, p2)

                if random.random() < self.mutation_rate:
                    m1, m2 = sorted(random.sample(range(1, len(child)), 2))
                    child[m1:m2] = reversed(child[m1:m2])
                next_gen.append(child)
            pop = next_gen

        # 🎯 ARTIK DÖNGÜNÜN TAMAMEN DIŞINDAYIZ:
        # 100 jenerasyon tamamen bittiğinde sadece 1 KEZ çalışarak cila atar, asla yavaşlatma yapmaz!
        pop = sorted(pop, key=lambda x: self.calculate_matrix_dist(x, city_mapping))
        champion_ga_route = pop[0]

        final_3opt_route = self.three_opt(champion_ga_route, city_mapping)
        final_dist = self.calculate_matrix_dist(final_3opt_route, city_mapping)

        # 3-Opt Sonrası Raporlama Hesaplamaları
        total_straight_dist = 0
        for i in range(len(final_3opt_route)):
            c1 = final_3opt_route[i]
            c2 = final_3opt_route[(i + 1) % len(final_3opt_route)]
            R = 6371.0
            lat1, lon1 = math.radians(c1['lat']), math.radians(c1['lng'])
            lat2, lon2 = math.radians(c2['lat']), math.radians(c2['lng'])
            a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
            total_straight_dist += R * (2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))

        total_fuel = (final_dist / 100) * 22
        log_analysis = logistics_logic.calculate_logistics(final_dist, total_fuel, (final_dist / 90) * 60)
        inefficiency = ((initial_dist - final_dist) / initial_dist) * 100 if initial_dist > 0 else 0

        socketio.emit('best_route', {
            'generation': "ОСТАТОЧНА РОТАЦІЯ (Локальне покращення 3-Opt)",
            'distance': round(final_dist, 2),
            'distance_h': round(total_straight_dist, 2),
            'distance_o': round(final_dist, 2),
            'inefficiency': round(inefficiency, 1),
            'travel_time': f"{int(final_dist // 90)}s {int((final_dist % 90) * 0.6)}dk",
            'fuel': round(total_fuel, 2),
            'route': final_3opt_route + [final_3opt_route[0]],
            'genes': [city_mapping[id(city)] for city in final_3opt_route] + [city_mapping[id(final_3opt_route[0])]],
            'logistics': log_analysis
        })

        socketio.emit('simulation_complete')


@socketio.on('update_speed')
def handle_update_speed(data):
    """Kullanıcı simülasyon esnasında çubuğu kaydırdıkça hızı canlı günceller"""
    global current_ga_speed
    current_ga_speed = float(data.get('speed', 50.0))


@socketio.on('start_ga')
def handle_ga(data):
    global current_ga_speed
    cities = data.get('cities', [])
    pop_size = int(data.get('pop_size', 50))
    mutation_rate = float(data.get('mutation_rate', 0.05))
    speed = float(data.get('speed', 90))
    max_gen = int(data.get('max_gen', 100))

    if len(cities) < 2:
        return

    current_ga_speed = speed

    ga = GeneticAlgorithm(cities, pop_size, mutation_rate, speed, max_gen)
    ga.run()


if __name__ == '__main__':
    print("Çalışıyor")
    socketio.run(app, debug=True, port=5000, allow_unsafe_werkzeug=True)