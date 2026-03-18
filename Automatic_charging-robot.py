# 导入必要的库
import pygame  # 用于可视化
import random  # 生成随机数
import math    # 数学运算
from collections import deque  # 双端队列优化操作

# 全局常量定义
WIDTH, HEIGHT = 1000, 800  # 窗口尺寸
ROBOT_COUNT = 4            # 机器人数量
BATTERY_CAPACITY = ROBOT_COUNT * 2  # 电池总容量
CHARGE_STATION = (80, 80)  # 充电站初始坐标(x,y)
VEHICLE_COUNTS = [5, 20, 50]  # 测试用的不同车辆规模
SIM_DURATION = 2520        # 总模拟时间(单位：帧)
MAX_STAY_DURATION = 300    # 车辆最大等待时间(单位：帧)
POST_CHARGE_DELAY = 15     # 充电后延迟离场时间
MOVING_ENERGY_COST = 0.02  # 移动基础能耗系数
CHARGING_ENERGY_FACTOR = 0.15  # 充电能耗系数
SWAP_TIME = 1 * 30         # 电池更换冷却时间(单位：帧)
LOW_BATTERY_THRESHOLD = 10 # 低电量警戒阈值

# 颜色配置字典
COLORS = {
    "background": (245, 245, 245),  # 浅灰色背景
    "vehicle": (255, 107, 107),     # 待充电车辆红色
    "charged": (96, 179, 70),       # 已充满车辆绿色
    "robot": (70, 130, 180),        # 机器人深蓝色
    "station": (255, 191, 0),       # 充电站金色
    "text": (64, 64, 64),           # 文字深灰色
    "waiting": (255, 165, 0),       # 等待状态橙色
    "swapping": (128, 0, 128)       # 更换电池紫色
}

class Vehicle:
    """车辆类：表示需要充电的服务对象"""
    def __init__(self, vid, arrive, pos, battery, leave, required):
        self.id = vid               # 车辆唯一标识
        self.arrive_time = arrive   # 到达时间
        self.pos = pos              # 位置坐标(x,y)
        self.battery = battery      # 当前电量百分比
        self.leave_time = leave     # 计划离场时间
        self.required = required    # 需要充到的目标电量
        self.charged = False        # 充电完成标志
        self.assigned_robot = None  # 分配的机器人引用
        self.waiting_since = None   # 开始等待时间
        self.has_departed = False   # 离场标志
        self.charge_complete_time = None  # 充电完成时刻

class Robot:
    """机器人类：充电服务执行者"""
    def __init__(self, rid, pos):
        self.id = rid               # 机器人唯一标识
        self.pos = list(pos)        # 当前坐标位置
        self.battery = 100          # 初始电量100%
        self.target_vehicle = None  # 目标车辆引用
        self.state = "IDLE"         # 状态：IDLE/移动/充电/返回
        self.path = []              # 行驶路径点列表
        self.swap_timer = 0         # 电池更换倒计时
        self.battery_deposited = False  # 是否已存放电池
    
    def dynamic_energy_cost(self):
        """根据剩余电量调整能耗（<25%时增加15%能耗）"""
        return MOVING_ENERGY_COST * (0.85 if self.battery < 25 else 1.0)
    
    def calculate_energy_consumption(self, target_pos):
        """计算到达目标位置的预计能耗"""
        distance = math.dist(self.pos, target_pos)  # 欧几里得距离
        steps = max(1, int(distance // 2))  # 每2像素为一步
        return steps * self.dynamic_energy_cost()

class ChargingStation:
    """充电站类：管理电池资源"""
    def __init__(self):
        self.total_batteries = BATTERY_CAPACITY  # 总电池容量
        self.charging_batteries = []  # 正在充电的电池列表
        self.available = self.total_batteries - ROBOT_COUNT  # 可用电池数
    
    def update(self):
        """更新充电状态，处理电池充电动作"""
        new_charging = []
        finished = 0
        
        # 更新所有正在充电的电池
        for bat in self.charging_batteries:
            # 动态充电速率：电量越低充得越快
            charge_rate = 5 / (1 + bat/20) if bat < 50 else 3 / (1 + bat/40)
            new_bat = min(100, bat + charge_rate)  # 计算新电量
            
            if new_bat >= 100:
                finished += 1  # 完成充电的电池数
            else:
                new_charging.append(new_bat)  # 未完成的继续充电
        
        # 更新充电列表和可用数量
        self.charging_batteries = new_charging
        self.available = min(self.total_batteries - len(self.charging_batteries),
                           self.available + finished)

class Simulator:
    """模拟器主类：管理整个系统运行"""
    def __init__(self, vehicle_count, strategy):
        pygame.init()
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()  # 控制帧率
        self._init_font()  # 初始化字体
        self.vehicles = []  # 车辆列表
        # 初始化机器人（初始位置在充电站）
        self.robots = [Robot(i, CHARGE_STATION) for i in range(ROBOT_COUNT)]
        self.station = ChargingStation()  # 创建充电站实例
        self.strategy = strategy  # 调度策略
        self.time = 0  # 当前时间计数器
        self.completed = 0  # 已完成充电车辆数
        self.total_energy = 0  # 总能耗统计
        self.waiting_queue = deque()  # 等待队列
        self.all_charged_time = None  # 所有车辆完成时间
        self.vehicle_count = vehicle_count  # 当前场景车辆数
        self.generated_vehicles = 0  # 已生成车辆数
        # 生成车辆到达时间（均匀分布）
        self.vehicle_gen_times = sorted([random.randint(0, SIM_DURATION) 
                                        for _ in range(vehicle_count)])
    
    def _init_font(self):
        """初始化字体（优先使用中文字体）"""
        try:
            self.font = pygame.font.SysFont('simhei', 16)
        except:
            self.font = pygame.font.Font(None, 16)
    
    def generate_vehicle(self):
        """按预定时间生成车辆"""
        if self.generated_vehicles < self.vehicle_count:
            arrive = self.vehicle_gen_times[self.generated_vehicles]
            if self.time >= arrive:
                # 随机生成车辆位置（避开边缘）
                pos = (random.randint(100, WIDTH-250), 
                      random.randint(100, HEIGHT-100))
                battery = random.randint(20, 50)  # 初始电量
                # 离场时间在到达基础上增加随机时长
                leave = arrive + random.randint(420, 1260)
                required = random.randint(80, 100)  # 目标电量
                # 创建新车辆并加入列表
                self.vehicles.append(Vehicle(self.generated_vehicles, arrive, 
                                           pos, battery, leave, required))
                self.generated_vehicles += 1
    
    def calculate_path(self, start, end):
        """计算两点之间的移动路径（直线插值）"""
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        distance = math.hypot(dx, dy)  # 计算直线距离
        steps = max(1, int(distance // 2))  # 计算步数
        # 生成路径点列表
        return [(start[0] + dx*i/steps, start[1] + dy*i/steps) 
                for i in range(1, steps+1)]
    
    def dispatch_robots(self):
        """机器人调度核心算法"""
        # 获取空闲机器人
        idle_robots = [r for r in self.robots if r.state == "IDLE"]
        
        # 获取需要充电的有效车辆（按紧迫度排序）
        active_vehicles = sorted(
            [v for v in self.vehicles 
             if not v.has_departed 
             and self.time >= v.arrive_time
             and not v.charged 
             and not v.assigned_robot],
            key=lambda x: (x.leave_time - self.time) / (math.dist(x.pos, CHARGE_STATION) + 1)
        )
        
        all_vehicles = list(self.waiting_queue) + active_vehicles
        self.waiting_queue.clear()
        
        for robot in idle_robots:
            best_vehicle = None
            min_score = float('inf')
            
            # 根据不同策略评估最优车辆
            for vehicle in all_vehicles:
                if vehicle.assigned_robot or self.time >= vehicle.leave_time + MAX_STAY_DURATION:
                    continue
                
                distance = math.dist(robot.pos, vehicle.pos)
                remaining = vehicle.required - vehicle.battery
                
                # 不同调度策略评分计算
                if self.strategy == 'distance':
                    score = distance * 0.7 + remaining * 0.3  # 距离优先
                elif self.strategy == 'task':
                    score = -remaining * 0.8 + distance * 0.2  # 任务量优先
                elif self.strategy == 'urgency':
                    time_left = (vehicle.leave_time + MAX_STAY_DURATION) - self.time
                    score = (remaining / (time_left + 1)) * 100  # 紧急程度
                
                if score < min_score:
                    min_score = score
                    best_vehicle = vehicle
            
            if best_vehicle:
                self.assign_vehicle(robot, best_vehicle)
                all_vehicles.remove(best_vehicle)
        
        # 剩余未分配车辆进入等待队列
        self.waiting_queue.extend([v for v in all_vehicles if not v.assigned_robot])
    
    def assign_vehicle(self, robot, vehicle):
        """为机器人分配车辆"""
        if self.time >= vehicle.leave_time + MAX_STAY_DURATION:
            return  # 超时车辆不分配
        
        # 计算往返能耗
        to_vehicle = robot.calculate_energy_consumption(vehicle.pos)
        charging = (vehicle.required - vehicle.battery) * CHARGING_ENERGY_FACTOR
        return_trip = robot.calculate_energy_consumption(CHARGE_STATION)
        total_need = to_vehicle + charging + return_trip
        
        # 电量不足时先返回充电
        if robot.battery < max(total_need * 1.15, LOW_BATTERY_THRESHOLD):
            self.initiate_smart_return(robot)
            return
        
        # 正式分配
        robot.target_vehicle = vehicle
        vehicle.assigned_robot = robot
        vehicle.waiting_since = None
        robot.path = self.calculate_path(robot.pos, vehicle.pos)  # 规划路径
        robot.state = "MOVING"  # 状态变更为移动
    
    def update_robots(self):
        """更新所有机器人状态"""
        for robot in self.robots:
            if robot.state == "MOVING":
                self.handle_moving_state(robot)
            elif robot.state == "CHARGING":
                self.handle_charging_state(robot)
            elif robot.state == "RETURNING":
                self.handle_returning_state(robot)
    
    def handle_moving_state(self, robot):
        """处理移动状态"""
        if not robot.path:
            vehicle = robot.target_vehicle
            # 车辆超时则取消任务
            if vehicle and self.time >= vehicle.leave_time + MAX_STAY_DURATION:
                vehicle.assigned_robot = None
                robot.target_vehicle = None
                robot.state = "IDLE"
                self.dispatch_robots()
                return
            
            robot.state = "CHARGING"  # 到达车辆位置，开始充电
            return
        
        # 移动一步并消耗电量
        next_pos = robot.path.pop(0)
        robot.pos = next_pos
        consumed = robot.dynamic_energy_cost()
        robot.battery = max(0, robot.battery - consumed)
        self.total_energy += consumed
        
        # 电量不足时启动智能返回
        return_energy = robot.calculate_energy_consumption(CHARGE_STATION)
        if robot.battery < max(return_energy * 1.1, LOW_BATTERY_THRESHOLD):
            self.initiate_smart_return(robot)
    
    def handle_charging_state(self, robot):
        """处理充电状态"""
        vehicle = robot.target_vehicle
        # 车辆超时或不存在则结束任务
        if not vehicle or self.time >= vehicle.leave_time + MAX_STAY_DURATION:
            if vehicle:
                vehicle.assigned_robot = None
            robot.target_vehicle = None
            robot.state = "IDLE"
            self.dispatch_robots()
            return
        
        # 充电过程
        charge_rate = 3 / (1 + (vehicle.battery ** 1.2) / 25)  # 动态充电速度
        vehicle.battery = min(vehicle.required, vehicle.battery + charge_rate)
        consumed = charge_rate * CHARGING_ENERGY_FACTOR * 0.7  # 充电能耗
        robot.battery = max(0, robot.battery - consumed)
        self.total_energy += consumed
        
        # 充满则完成
        if vehicle.battery >= vehicle.required:
            self.complete_charging(robot)
    
    def complete_charging(self, robot):
        """完成充电任务"""
        vehicle = robot.target_vehicle
        if not vehicle:
            return
        
        vehicle.charged = True
        vehicle.charge_complete_time = self.time
        vehicle.assigned_robot = None
        self.completed += 1
        robot.state = "IDLE"
        self.dispatch_robots()
    
    def handle_returning_state(self, robot):
        """处理返回充电站状态"""
        if not robot.path:
            if not robot.battery_deposited:
                # 存放电池
                self.station.charging_batteries.append(robot.battery)
                robot.battery_deposited = True
                robot.swap_timer = SWAP_TIME  # 启动冷却计时
            
            if robot.swap_timer > 0:
                robot.swap_timer -= 1
            else:
                # 电池更换完成，重新获取电池
                if self.station.available > 0:
                    self.station.available -= 1
                    robot.battery = 100
                    robot.state = "IDLE"
                    robot.battery_deposited = False
                    self.dispatch_robots()
            return
        
        # 移动一步
        next_pos = robot.path.pop(0)
        robot.pos = next_pos
        consumed = robot.dynamic_energy_cost()
        robot.battery = max(0, robot.battery - consumed)
        self.total_energy += consumed
    
    def initiate_smart_return(self, robot):
        """启动智能返回充电站"""
        if robot.target_vehicle:
            vehicle = robot.target_vehicle
            vehicle.assigned_robot = None
            if not vehicle.charged:
                vehicle.waiting_since = self.time
                self.waiting_queue.appendleft(vehicle)
            robot.target_vehicle = None
        
        robot.state = "RETURNING"
        robot.path = self.calculate_path(robot.pos, CHARGE_STATION)
        robot.battery_deposited = False
    
    def update_vehicle_status(self):
        """更新车辆状态"""
        for v in self.vehicles:
            # 充满后延迟离场
            if v.charged and v.charge_complete_time is not None:
                if self.time >= v.charge_complete_time + POST_CHARGE_DELAY:
                    v.has_departed = True
            # 超时未充电则离场
            elif not v.charged and self.time >= v.leave_time + MAX_STAY_DURATION:
                v.has_departed = True
                if v.assigned_robot:
                    robot = v.assigned_robot
                    v.assigned_robot = None
                    if robot.target_vehicle == v:
                        robot.target_vehicle = None
                        robot.state = "IDLE"
                        self.dispatch_robots()
    
    def should_continue_simulation(self):
        """判断是否继续模拟"""
        active_vehicles = sum(
            not v.has_departed 
            and self.time >= v.arrive_time 
            for v in self.vehicles
        )
        if active_vehicles == 0 and self.generated_vehicles == self.vehicle_count:
            if self.all_charged_time is None:
                self.all_charged_time = self.time
            return self.time < self.all_charged_time + 30
        return self.time < SIM_DURATION * 2
    
    def draw_robot(self, robot):
        """绘制机器人图形"""
        state_colors = {
            "IDLE": COLORS["robot"],
            "MOVING": COLORS["robot"],
            "CHARGING": (0, 191, 255),  # 亮蓝色
            "RETURNING": (255, 0, 0)    # 红色
        }
        # 绘制机器人主体
        pygame.draw.circle(self.screen, state_colors[robot.state],
                         (int(robot.pos[0]), int(robot.pos[1])), 8)
        
        # 绘制电量信息
        if self.font:
            status_text = f"{robot.battery:.0f}%"
            if robot.state == "RETURNING" and robot.battery_deposited:
                status_text += f"({robot.swap_timer//30}s)"  # 显示剩余冷却时间
            text_surf = self.font.render(status_text, True, COLORS["text"])
            self.screen.blit(text_surf, (robot.pos[0]+10, robot.pos[1]-8))
    
    def draw_vehicle(self, vehicle):
        """绘制车辆图形"""
        if vehicle.has_departed or self.time < vehicle.arrive_time:
            return
        
        # 透明度动画效果
        alpha = 255 if vehicle.charged else int(255 * (0.5 + 0.5 * math.sin(self.time/10)))
        color = COLORS["charged"] if vehicle.charged else \
               COLORS["waiting"] if vehicle.waiting_since else \
               COLORS["vehicle"]
        
        # 绘制车辆圆点
        pygame.draw.circle(self.screen, color + (alpha,), 
                         (int(vehicle.pos[0]), int(vehicle.pos[1])), 10)
        
        # 绘制车辆信息
        if self.font:
            text = f"{vehicle.battery:.1f}% ▲" if vehicle.assigned_robot else \
                  "充电完成" if vehicle.charged else \
                  f"{vehicle.battery:.1f}%"
            text_surf = self.font.render(text, True, COLORS["text"])
            self.screen.blit(text_surf, (vehicle.pos[0]+15, vehicle.pos[1]-8))
    
    def draw_info_panel(self):
        """绘制右侧信息面板"""
        panel_x = WIDTH - 220
        # 绘制信息面板背景
        pygame.draw.rect(self.screen, (230, 230, 230), 
                        (panel_x-10, 10, 230, HEIGHT-20), border_radius=8)
        
        # 计算统计数据
        total_vehicles = len(self.vehicles)
        departed_vehicles = sum(v.has_departed for v in self.vehicles)
        active_vehicles = sum(
            not v.has_departed 
            and self.time >= v.arrive_time 
            for v in self.vehicles
        )
        
        # 信息文本内容
        info_lines = [
            f"时间: {self.time//60:02d}:{self.time%60:02d}",
            f"总车辆: {self.vehicle_count}",
            f"已生成: {self.generated_vehicles}",
            f"在场: {active_vehicles}",
            f"完成充电: {self.completed}",
            f"能耗: {self.total_energy:.1f}%",
            "--- 充电站 ---",
            f"总电池: {self.station.total_batteries}",
            f"可用: {self.station.available}",
            f"充电中: {len(self.station.charging_batteries)}",
            "--- 机器人 ---",
            f"工作: {ROBOT_COUNT - sum(1 for r in self.robots if r.state=='IDLE')}/{ROBOT_COUNT}",
            "--- 策略 ---",
            {"distance":"就近调度", "task":"任务优先", "urgency":"紧急程度"}[self.strategy]
        ]
        
        # 绘制每行文本
        for i, text in enumerate(info_lines):
            text_surf = self.font.render(text, True, COLORS["text"])
            self.screen.blit(text_surf, (panel_x, 15 + i*22))
    
    def run(self):
        """模拟主循环"""
        running = True
        while running and self.should_continue_simulation():
            # 事件处理
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
            
            # 清屏
            self.screen.fill(COLORS["background"])
            
            # 生成新车辆
            self.generate_vehicle()
            
            # 更新车辆状态
            self.update_vehicle_status()
            
            # 更新充电站状态
            self.station.update()
            
            # 机器人调度
            self.dispatch_robots()
            
            # 更新机器人状态
            self.update_robots()
            
            # 绘制充电站
            pygame.draw.circle(self.screen, COLORS["station"], CHARGE_STATION, 20)
            
            # 绘制所有车辆
            for v in self.vehicles:
                self.draw_vehicle(v)
            
            # 绘制所有机器人
            for r in self.robots:
                self.draw_robot(r)
            
            # 绘制信息面板
            self.draw_info_panel()
            
            # 更新显示
            pygame.display.flip()
            
            # 时间推进
            self.time += 1
            self.clock.tick(30)  # 限制帧率为30FPS

if __name__ == "__main__":
    # 启动信息
    print(f"当前配置：{ROBOT_COUNT}个机器人，{BATTERY_CAPACITY}个电池")
    print("请选择调度策略：1.就近 2.任务量 3.紧急")
    choice = input("请输入选项(1-3): ").strip()
    strategies = {'1':'distance', '2':'task', '3':'urgency'}
    
    # 运行不同规模场景
    for scale in VEHICLE_COUNTS:
        print(f"\n开始模拟：{scale}辆车场景...")
        sim = Simulator(scale, strategies.get(choice, 'distance'))
        sim.run()