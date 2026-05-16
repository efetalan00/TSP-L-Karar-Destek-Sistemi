import math
import random
import requests
import time
from logistics_engine import LogisticsEngine
logistics_logic = LogisticsEngine()


class GeneticAlgorithm:
    def __init__(self, cities, pop_size, mutation_rate, speed):
        self.cities = cities
        self.pop_size = int(pop_size)
        self.mutation_rate = float(mutation_rate)
        self.speed = float(speed)
        self.cache = {}
        self.cost_matrix = {}

    def create_cost_matrix(self):
        size = len(self.cities)
        coords = ";".join([f"{c['lng']},{c['lat']}" for c in self.cities])
        try:
            url = f"http://router.project-osrm.org/table/v1/driving/{coords}?annotations=distance"
            r = requests.get(url, timeout=5).json()
            if r['code'] == 'Ok':
                for i in range(size):
                    for j in range(size):
                        if i == j: continue
                        pair = tuple(sorted((i, j)))
                        self.cost_matrix[pair] = r['distances'][i][j] / 1000
            else:
                raise Exception("OSRM Table Error")
        except:
            for i in range(size):
                for j in range(size):
                    if i == j: continue
                    pair = tuple(sorted((i, j)))
                    if pair not in self.cost_matrix:
                        self.cost_matrix[pair] = self.haversine(self.cities[i], self.cities[j])

    def haversine(self, c1, c2):
        R = 6371
        lat1, lon1 = math.radians(c1['lat']), math.radians(c1['lng'])
        lat2, lon2 = math.radians(c2['lat']), math.radians(c2['lng'])
        dlat, dlon = lat2 - lat1, lon2 - lon1
        a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        return 2 * R * math.asin(math.sqrt(a))

    def get_osrm_distance(self, route):
        full_route = route + [route[0]]
        coords = ";".join([f"{c['lng']},{c['lat']}" for c in full_route])
        if coords in self.cache: return self.cache[coords]
        url = f"http://router.project-osrm.org/route/v1/driving/{coords}?overview=false"
        try:
            response = requests.get(url, timeout=2)
            data = response.json()
            if data['code'] == 'Ok':
                dist = data['routes'][0]['distance'] / 1000
                self.cache[coords] = dist
                return dist
        except:
            pass
        return sum(self.haversine(full_route[i], full_route[i + 1]) for i in range(len(full_route) - 1)) * 1.27

    # DÜZELTME 1: Metot artık sınıfın içinde ve mapping parametresi alıyor
    def calculate_matrix_dist(self, route, mapping):
        total = 0
        size = len(route)
        for i in range(size):
            # Şehir nesnesinin id'sini kullanarak mapping üzerinden indeksi bulur
            c1_idx = mapping[id(route[i])]
            c2_idx = mapping[id(route[(i + 1) % size])]
            pair = tuple(sorted((c1_idx, c2_idx)))
            total += self.cost_matrix.get(pair, 0)
        return total

    def crossover(self, p1, p2):
        # 0. indeksi (Depo) ayırıp güvenliğe alıyoruz
        depot = p1[0]
        p1_remaining = p1[1:]
        p2_remaining = p2[1:]

        size = len(p1_remaining)  # Artık depo hariç boyutla işlem yapıyoruz
        a, b = sorted(random.sample(range(size), 2))

        child_rem = [None] * size
        child_rem[a:b] = p1_remaining[a:b]

        p2_others = [item for item in p2_remaining if item not in child_rem]
        curr = 0
        for i in range(size):
            if child_rem[i] is None:
                child_rem[i] = p2_others[curr]
                curr += 1

        # En başa depoyu (p1[0]) geri takıp rotayı birleştiriyoruz
        return [depot] + child_rem

    # DÜZELTME 2: two_opt içindeki mesafe hesaplama güncellendi
    def two_opt(self, route, mapping):
        best_route = route[:]
        improved = True
        while improved:
            improved = False
            for i in range(1, len(best_route) - 2):
                for j in range(i + 1, len(best_route)):
                    if j - i == 1: continue
                    new_route = best_route[:]
                    new_route[i:j] = best_route[i:j][::-1]
                    if self.calculate_matrix_dist(new_route, mapping) < self.calculate_matrix_dist(best_route, mapping):
                        best_route = new_route
                        improved = True
        return best_route

    def nearest_neighbor_route(self):
        unvisited = self.cities[:]
        curr = unvisited.pop(random.randrange(len(unvisited)))
        route = [curr]
        while unvisited:
            next_city = min(unvisited, key=lambda city: self.haversine(curr, city))
            unvisited.remove(next_city)
            route.append(next_city)
            curr = next_city
        return route

    def run(self, socketio):
        self.create_cost_matrix()

        # HIZLANDIRMA: Eşleşme tablosu burada oluşturulur
        city_mapping = {id(city): i for i, city in enumerate(self.cities)}

        # MEVCUT YAPIYI KORUYARAK GÜNCELLEME
        depot = self.cities[0]
        other_cities = self.cities[1:]

        pop = []
        smart_count = max(1, self.pop_size // 5)
        for _ in range(smart_count):
            # Mevcut fonksiyonunu çağırıyoruz, yapısı aynı kalıyor
            pop.append(self.nearest_neighbor_route())

        while len(pop) < self.pop_size:
            # Sadece buradaki sample mantığını, depoyu sabit tutacak şekilde güncelledik
            shuffled = random.sample(other_cities, len(other_cities))
            pop.append([depot] + shuffled)

        best_dist_ever = float('inf')
        no_improvement_counter = 0
        improvement_threshold = 50

        for gen in range(1, 101):
            pop.sort(key=lambda x: self.calculate_matrix_dist(x, city_mapping))
            pop[0] = self.two_opt(pop[0], city_mapping)

            # 🎯 KODUN YAPISINI KORUYARAK HATAYI ÖNLEYEN KRİTİK TANIMLAMA:
            best_individual = pop[0]

            current_best_dist = self.calculate_matrix_dist(best_individual, city_mapping)

            if current_best_dist < best_dist_ever:
                best_dist_ever = current_best_dist
                no_improvement_counter = 0
            else:
                no_improvement_counter += 1

            if no_improvement_counter >= improvement_threshold:
                break

            dist_h = sum(self.haversine(best_individual[i], best_individual[(i + 1) % len(best_individual)]) for i in
                         range(len(best_individual)))
            dist_o = self.get_osrm_distance(best_individual)
            inefficiency = ((dist_o - dist_h) / dist_h * 100) if dist_h > 0 else 0
            fuel_per_100km = 6 + (max(0, self.speed - 80) ** 1.5) * 0.05
            total_fuel = (dist_o / 100) * fuel_per_100km
            total_minutes = (dist_o / self.speed) * 60
            days, rem = divmod(total_minutes, 1440)
            hours, minutes = divmod(rem, 60)
            time_str = f"{int(days)}g {int(hours)}s {int(minutes)}dk" if days > 0 else f"{int(hours)}s {int(minutes)}dk"

            log_analysis = logistics_logic.calculate_logistics(dist_o, total_fuel, (dist_o / self.speed) * 60)

            socketio.emit('best_route', {
                'generation': gen,
                'distance_h': round(dist_h, 2),
                'distance_o': round(dist_o, 2),
                'inefficiency': round(inefficiency, 1),
                'travel_time': time_str,
                'fuel': round(total_fuel, 2),

                # Mevcut satırı bul:
                'route': best_individual,

                # Şu şekilde değiştir:
                'route': best_individual + [best_individual[0]],

                'route': best_individual,
                # DÜZELTME 4: .index() yerine hızlı mapping kullanıldı
                # Rota listesinin sonuna başlangıç şehrini (Depo) görsel olarak ekle
                'genes': [city_mapping[id(city)] for city in best_individual] + [city_mapping[id(best_individual[0])]],
                'logistics': log_analysis
            })
            socketio.sleep(0.01)

            next_gen = pop[:2]
            while len(next_gen) < self.pop_size:
                # DÜZELTME 5: tournament içine city_mapping eklendi
                def tournament():
                    sub = random.sample(pop, 3)
                    return min(sub, key=lambda x: self.calculate_matrix_dist(x, city_mapping))

                p1 = tournament()
                p2 = tournament()
                child = self.crossover(p1, p2)

                if random.random() < self.mutation_rate:
                    m1, m2 = sorted(random.sample(range(len(child)), 2))
                    child[m1:m2] = reversed(child[m1:m2])

                next_gen.append(child)
            pop = next_gen

        socketio.emit('simulation_complete')