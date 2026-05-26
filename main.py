import sys
import time
import traceback
import subprocess
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By
from selenium.common.exceptions import TimeoutException, WebDriverException

# ==========================================
# 1. 静态配置与规则引擎 (Configuration & Rules)
# ==========================================
CONFIG = {
    # --- 账号配置 ---
    "USERNAME": "",
    "PASSWORD": "",
    
    # --- 系统配置 ---
    "LOGIN_URL": "https://ce.fudan.edu.cn",
    "WAIT_TIMEOUT": 10,
    "SHORT_TIMEOUT": 2
}

EVAL_RULES = {
    "反向评分": {"type": "radio", "index": -1},
    "是否会向其他同学推荐这位老师": {"type": "radio", "index": 0, "text": "老师极具学术视野，授课极具启发性。"},
    "这门课程让您在哪些方面受益很大": {"type": "checkbox", "indices": [0, 1, 2, 3, 4]},
    "可以从哪些方面进行完善": {"type": "checkbox", "indices": [-1]},
    "DEFAULT": {"type": "radio", "index": 0}
}

# ==========================================
# 2. 自动化评教核心类 (Core Controller)
# ==========================================
class FudanEvaluator:
    def __init__(self, username: str, password: str):
        self.username = username
        self.password = password
        self.driver = None
        self.wait = None
        
        self._kill_zombie_processes()
        self._init_driver()

    def _kill_zombie_processes(self):
        """物理级清场，防止端口死锁"""
        subprocess.run(["taskkill", "/f", "/im", "chromedriver.exe"], stderr=subprocess.DEVNULL)
        subprocess.run(["taskkill", "/f", "/im", "chrome.exe"], stderr=subprocess.DEVNULL)
        time.sleep(1)

    def _init_driver(self):
        """初始化浏览器及反爬装甲"""
        print("====== 正在启动核心驱动 ======")
        chrome_options = Options()
        chrome_options.add_experimental_option('excludeSwitches', ['enable-automation'])
        chrome_options.add_experimental_option('useAutomationExtension', False)
        chrome_options.add_argument('--disable-blink-features=AutomationControlled')

        try:
            self.driver = webdriver.Chrome(options=chrome_options)
            self.driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {
                'source': 'Object.defineProperty(navigator, "webdriver", {get: () => undefined})'
            })
            self.wait = WebDriverWait(self.driver, CONFIG["WAIT_TIMEOUT"])
            print("[OK] Chrome 驱动挂载成功")
        except WebDriverException as e:
            print(f"[ERROR] 驱动初始化失败: {e}")
            sys.exit(1)

    def login(self):
        """执行统一身份认证"""
        print("\n[阶段一] 请求身份鉴权...")
        self.driver.get(CONFIG["LOGIN_URL"])
        try:
            usr = self.wait.until(EC.presence_of_element_located((By.ID, 'login-username')))
            pwd = self.wait.until(EC.presence_of_element_located((By.ID, 'login-password')))
            usr.send_keys(self.username)
            pwd.send_keys(self.password)
            
            submit = self.wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, 'button.content_submit')))
            submit.click()
            print("[OK] 鉴权通过，进入主系统")

            eval_btn = self.wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, 'span.MyTask__edit--b8Xtr')))
            eval_btn.click()
            time.sleep(1)
        except TimeoutException:
            print("[ERROR] 登录阶段超时或元素结构变更")
            raise

    def process_evaluations(self):
        """处理任务队列的主循环"""
        print("\n[阶段二] 启动评教任务队列轮询...")
        while True:
            try:
                self.wait.until(EC.presence_of_element_located((By.XPATH, "//*[contains(text(), '评价')]")))
                time.sleep(1) 
                
                tasks = self.driver.find_elements(By.XPATH, "//span[text()='评价']")
                if not tasks:
                    print("\n[FINISH] 任务队列已清空，全部评教完成！")
                    break
                    
                print(f"-> 发现 {len(tasks)} 个待办任务。正在处理当前队列首项...")
                tasks[0].click()
                
                self._execute_form_flow()
                
            except Exception as e:
                print(f"\n[WARNING] 当前课程处理异常，将被跳过。错误栈: {e}")
                self.driver.refresh()
                time.sleep(2)

    def _execute_form_flow(self):
        """执行单次表单填写与提交的完整生命周期"""
        is_multi_teacher = False
        try:
            short_wait = WebDriverWait(self.driver, CONFIG["SHORT_TIMEOUT"])
            got_it_btn = short_wait.until(EC.element_to_be_clickable((By.XPATH, "//button[.//span[text()='我知道了']]")))
            is_multi_teacher = True
            got_it_btn.click()
            time.sleep(1)
        except TimeoutException:
            pass 

        self._fill_questionnaire()
        self._submit_and_confirm(is_multi_teacher)

    def _fill_questionnaire(self):
        """规则引擎驱动的填涂逻辑"""
        block_class = "index__subject--m07WV"
        self.wait.until(EC.presence_of_element_located((By.CLASS_NAME, block_class)))
        blocks = self.driver.find_elements(By.CLASS_NAME, block_class)
        
        for block in blocks:
            q_text = block.text
            matched_rule = EVAL_RULES["DEFAULT"]
            
            for keyword, rule in EVAL_RULES.items():
                if keyword != "DEFAULT" and keyword in q_text:
                    matched_rule = rule
                    break
            
            options = block.find_elements(By.CSS_SELECTOR, ".ant-radio-wrapper, .ant-checkbox-wrapper")
            if not options:
                continue
                
            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", options[0])
            time.sleep(0.2)
            
            if matched_rule["type"] == "radio":
                idx = matched_rule["index"]
                if len(options) > abs(idx) or idx == -1:
                    options[idx].click()
            elif matched_rule["type"] == "checkbox":
                for idx in matched_rule["indices"]:
                    if idx < len(options):
                        options[idx].click()
                        
            if "text" in matched_rule:
                time.sleep(0.5)
                inputs = block.find_elements(By.CSS_SELECTOR, "input[type='text'], textarea, .ant-input")
                for inp in inputs:
                    if inp.is_displayed():
                        inp.clear()
                        inp.send_keys(matched_rule["text"])

    def _submit_and_confirm(self, is_multi_teacher: bool):
        """执行提交状态机的状态跃迁"""
        submit_btn = self.wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button.index__submit--jiKIA")))
        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", submit_btn)
        time.sleep(0.5)
        submit_btn.click()
        
        confirm_textarea = self.wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "textarea.ant-input")))
        confirm_textarea.clear()
        confirm_textarea.send_keys("该课程教学安排合理，教师认真负责。") 
        time.sleep(0.5)
        
        confirm_btn_1 = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//button[contains(@class, 'ant-btn-primary') and .//span[contains(text(), '确 定')]]")))
        confirm_btn_1.click()
        
        if is_multi_teacher:
            multi_confirm = self.wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button.index__button--DgmH_.ant-btn-primary")))
            multi_confirm.click()
        else:
            self.wait.until(EC.presence_of_element_located((By.XPATH, "//*[contains(text(), '成功')]")))
            time.sleep(0.5)
            final_confirm = self.wait.until(EC.element_to_be_clickable((By.XPATH, "//button[contains(@class, 'ant-btn') and .//span[text()='确 定']]")))
            final_confirm.click()

        print("[OK] 当前任务数据写入成功")
        self.driver.back()
        self.driver.refresh()
        time.sleep(1)

    def teardown(self):
        """生命周期终点：资源安全释放"""
        print("\n====== 执行资源释放 ======")
        if self.driver:
            self.driver.quit()
            print("[OK] 浏览器驱动已卸载")

# ==========================================
# 3. 应用程序入口 (Main Entry)
# ==========================================
if __name__ == "__main__":
    # 直接从静态配置区读取涉密信息，实现纯后台无人值守运行
    evaluator = FudanEvaluator(CONFIG["USERNAME"], CONFIG["PASSWORD"])
    
    try:
        evaluator.login()
        evaluator.process_evaluations()
    except KeyboardInterrupt:
        print("\n[ABORT] 接收到中断信号，正在终止任务流水线...")
    except Exception as e:
        print(f"\n[FATAL] 发生不可恢复的系统级错误:\n")
        traceback.print_exc()
    finally:
        evaluator.teardown()