import re
from flask import Flask, request, jsonify
from flask_cors import CORS
import requests
from werkzeug.utils import secure_filename
import pandas as pd
import tempfile
import os

app = Flask(__name__)
CORS(app)

# 在类定义后添加全局变量
standard_cases = []  # 存储标准测试用例
UPLOAD_FOLDER = tempfile.gettempdir()  # 使用临时文件夹
ALLOWED_EXTENSIONS = {'csv', 'xlsx', 'xls'}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


class StandardCaseProcessor:
    """标准测试用例处理器"""

    def __init__(self):
        self.cases = []

    def load_from_file(self, file_path):
        """从文件加载标准测试用例"""
        try:
            if file_path.endswith('.csv'):
                df = pd.read_csv(file_path, encoding='utf-8')
            elif file_path.endswith('.xlsx') or file_path.endswith('.xls'):
                df = pd.read_excel(file_path)
            else:
                return False, "不支持的文件格式"

            # 确保有必要的列
            required_columns = ['测试用例标题', '前置条件', '操作步骤', '预期结果']
            missing_columns = [col for col in required_columns if col not in df.columns]
            if missing_columns:
                return False, f"缺少必要的列: {missing_columns}"

            self.cases = []
            for _, row in df.iterrows():
                case = {
                    'title': str(row['测试用例标题']).strip(),
                    'preconditions': self._parse_list_field(row['前置条件']),
                    'steps': self._parse_list_field(row['操作步骤']),
                    'expectedResults': self._parse_list_field(row['预期结果'])
                }
                self.cases.append(case)

            return True, f"成功加载 {len(self.cases)} 条标准测试用例"

        except Exception as e:
            return False, f"加载文件失败: {str(e)}"

    def _parse_list_field(self, field):
        """解析列表字段"""
        if pd.isna(field):
            return []
        if isinstance(field, str):
            # 按分号或换行分割
            items = [item.strip() for item in field.replace('；', ';').split(';') if item.strip()]
            if len(items) == 1 and '\n' in field:
                items = [item.strip() for item in field.split('\n') if item.strip()]
            return items
        return [str(field).strip()]

    def clear(self):
        """清除标准测试用例"""
        self.cases = []
        return True


# 创建标准用例处理器实例
standard_processor = StandardCaseProcessor()


class VolcEngineClient:
    def __init__(self):
        self.api_key = "7176a9f1-8b69-4e4e-99f9-a14ac08a6958"  # 使用第二个文件的密钥
        self.host = "ark.cn-beijing.volces.com"
        self.model = "doubao-seed-1-6-vision-250815"

    def generate_test_cases(self, prompt):
        """调用火山方舟API生成测试用例"""
        try:
            url = f"https://{self.host}/api/v3/chat/completions"
            headers = {
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {self.api_key}'
            }

            # 修正payload结构 - 确保messages格式正确
            payload = {
                "model": self.model,
                "messages": [
                    {
                        "role": "system",
                        "content": """你是一个专业的测试工程师，非常擅长全面的生成测试用例
请严格按照以下要求生成测试用例：
1. 必须包含边界条件测试（边界值分析、临界值测试）
2. 每个测试用例必须完整包含：标题、前置条件、操作步骤、预期结果
3. 操作步骤和预期结果使用数字编号列表
4. 测试用例之间用三个等号（===）分隔
5. 对于每个功能点，都要考虑：
   - 正常情况
   - 异常情况  
   - 边界情况
6. **边界测试具体策略**：
   - 对于数值字段：测试最小值、最大值、刚好等于边界、比边界大1、比边界小1
   - 对于时间限制：测试刚好到期、刚过期、还有大量时间
   - 对于格式要求：测试刚好符合、差一点不符合、极端格式
   - 对于次数限制：测试刚好达到次数、差一次达到、超过一次"""
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "temperature": 0.8,
                "max_tokens": 4000,
                "top_p": 0.9
            }

            print(f"发送请求到火山方舟API，prompt长度: {len(prompt)}")

            response = requests.post(url, headers=headers, json=payload, timeout=300)
            print(f"API响应状态码: {response.status_code}")

            if response.status_code != 200:
                print(f"API错误响应: {response.text[:200]}")
                return {
                    'success': False,
                    'error': f'API返回错误: {response.status_code} - {response.text[:200]}'
                }

            result = response.json()

            if 'choices' in result and len(result['choices']) > 0:
                content = result['choices'][0]['message']['content']
                print(f"成功生成内容，长度: {len(content)}字符")
                return {
                    'success': True,
                    'content': content
                }
            else:
                error_msg = f'API响应格式异常: {result}'
                print(error_msg)
                return {
                    'success': False,
                    'error': error_msg
                }

        except requests.exceptions.Timeout:
            error_msg = 'API请求超时'
            print(error_msg)
            return {
                'success': False,
                'error': error_msg
            }
        except requests.exceptions.RequestException as e:
            error_msg = f'网络请求异常: {str(e)}'
            print(error_msg)
            return {
                'success': False,
                'error': error_msg
            }
        except Exception as e:
            error_msg = f'API请求失败: {str(e)}'
            print(error_msg)
            return {
                'success': False,
                'error': error_msg
            }

    def calculate_semantic_similarity(self, text1, text2):
        """调用火山方舟API计算两个文本的语义相似度 - 优化版"""
        try:
            url = f"https://{self.host}/api/v3/chat/completions"
            headers = {
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {self.api_key}'
            }

            # 简化的prompt，减少token使用
            prompt = f"""请计算这两个测试用例的语义相似度，只输出0-100的数字分数：

测试用例1: {text1}  # 限制长度
测试用例2: {text2}  # 限制长度"""

            payload = {
                "model": self.model,
                "messages": [
                    {
                        "role": "system",
                        "content": "你是测试用例相似度评估专家。请分析两个测试用例在测试目标、步骤和预期结果方面的相似性，输出0-100的整数分数，数字越大越相似。只输出分数，不要任何解释。"
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "temperature": 0.3,
                "max_tokens": 20,  # 减少token
                "top_p": 0.9
            }

            response = requests.post(url, headers=headers, json=payload, timeout=60)

            if response.status_code != 200:
                print(f"语义相似度API错误: {response.status_code}")
                return 0.5  # 返回默认值

            result = response.json()
            if 'choices' in result and len(result['choices']) > 0:
                content = result['choices'][0]['message']['content'].strip()

                # 提取数字
                import re
                numbers = re.findall(r'\d+', content)
                if numbers:
                    score = int(numbers[0])
                    # 确保分数在0-100范围内
                    score = max(0, min(100, score))
                    return score / 100.0
                else:
                    print(f"无法提取数字: {content}")
                    return 0.5
            else:
                print(f"API响应格式异常")
                return 0.5

        except Exception as e:
            print(f'语义相似度API请求失败: {str(e)}')
            return 0.5  # 默认值

    def batch_calculate_similarity(self, ai_texts, std_texts):
        """批量计算相似度 - 更高效的方法"""
        # 简化版本：抽样计算
        if not ai_texts or not std_texts:
            return 0

        # 只抽样比较，避免过多的API调用
        import random
        sample_size = min(3, len(ai_texts), len(std_texts))

        if sample_size == 0:
            return 0

        # 随机选择样本
        ai_samples = random.sample(ai_texts, sample_size)
        std_samples = random.sample(std_texts, sample_size)

        similarities = []
        for ai_text in ai_samples:
            for std_text in std_samples:
                similarity = self.calculate_semantic_similarity(ai_text, std_text)
                similarities.append(similarity)

        return sum(similarities) / len(similarities) if similarities else 0


class TestCaseProcessor:
    """测试用例处理器 - 整合了解析和评测功能"""

    def __init__(self):
        self.test_keywords = {
            '登录', '注册', '验证', '输入', '点击', '检查', '验证码',
            '密码', '用户名', '错误', '成功', '失败', '锁定', '超时',
            '边界', '异常', '正常', '必填', '格式', '长度', '邮箱',
            '有效期', '会话', '修改', '初始', '连续', '账户', '提示'
        }

        # 定义分类关键词
        self.boundary_keywords = {'边界', '临界', '刚好', '最小', '最大', '极限', '边缘', '临界值', '边界值'}
        self.exception_keywords = {'异常', '错误', '失败', '无效', '非法', '违规', '不当', '不正确', '错误处理',
                                   '异常处理','空'}

    def parse_ai_response(self, content):
        """解析AI响应为结构化的测试用例列表 - 改进版"""
        import re

        print(f"开始解析AI响应，内容长度: {len(content)}")
        print(f"前500字符: {content[:500]}")

        # 先尝试按各种可能的分隔符分割测试用例
        # 支持多种分隔符：===、---、### 等
        separators = ['===', '---', '###', '***', '测试用例']

        for sep in separators:
            case_texts = content.split(sep)
            if len(case_texts) > 1:  # 找到了有效的分隔符
                print(f"使用分隔符 '{sep}' 分割出 {len(case_texts)} 个片段")
                break
        else:
            # 如果没有找到分隔符，尝试按空行分割
            case_texts = re.split(r'\n\s*\n', content)
            print(f"按空行分割出 {len(case_texts)} 个片段")

        test_cases = []

        for case_index, case_text in enumerate(case_texts):
            if not case_text.strip():
                continue

            print(f"\n=== 解析第 {case_index + 1} 个用例 ===")
            print(f"用例文本前100字符: {case_text[:100]}...")

            test_case = {
                'title': '',
                'preconditions': [],
                'steps': [],
                'expectedResults': []
            }

            # 1. 解析标题 - 多种格式支持
            title_patterns = [
                r'标题[：:]\s*(.+?)(?=\n|$)',
                r'^([^：:\n]+?)(?=\n|$)',
                r'测试用例[：:]\s*(.+?)(?=\n|$)',
                r'^\s*\d+[\.、]?\s*(.+?)(?=\n|$)'
            ]

            for pattern in title_patterns:
                title_match = re.search(pattern, case_text, re.MULTILINE)
                if title_match:
                    test_case['title'] = title_match.group(1).strip()
                    print(f"找到标题: {test_case['title']}")
                    break

            if not test_case['title']:
                # 取第一行作为标题
                lines = [line.strip() for line in case_text.split('\n') if line.strip()]
                if lines:
                    test_case['title'] = lines[0]
                    print(f"使用第一行作为标题: {test_case['title']}")

            # 2. 解析前置条件 - 更灵活的解析
            preconditions_patterns = [
                r'前置条件[：:]\s*(.*?)(?=操作步骤|测试步骤|步骤|预期结果|$)',
                r'条件[：:]\s*(.*?)(?=操作步骤|测试步骤|步骤|预期结果|$)',
                r'前提[：:]\s*(.*?)(?=操作步骤|测试步骤|步骤|预期结果|$)'
            ]

            for pattern in preconditions_patterns:
                preconditions_match = re.search(pattern, case_text, re.DOTALL)
                if preconditions_match:
                    preconditions_text = preconditions_match.group(1)
                    # 清理和分割前置条件
                    lines = [line.strip() for line in preconditions_text.split('\n') if line.strip()]
                    for line in lines:
                        # 移除项目符号和编号
                        line = re.sub(r'^[•\-*·\d\.、]+\s*', '', line)
                        if line and not any(keyword in line for keyword in ['操作步骤', '步骤', '预期结果']):
                            test_case['preconditions'].append(line)
                    if test_case['preconditions']:
                        print(f"找到前置条件: {len(test_case['preconditions'])} 条")
                        break

            # 3. 解析操作步骤 - 更灵活的解析
            steps_patterns = [
                r'操作步骤[：:]\s*(.*?)(?=预期结果|$)',
                r'测试步骤[：:]\s*(.*?)(?=预期结果|$)',
                r'步骤[：:]\s*(.*?)(?=预期结果|$)'
            ]

            for pattern in steps_patterns:
                steps_match = re.search(pattern, case_text, re.DOTALL)
                if steps_match:
                    steps_text = steps_match.group(1)
                    # 提取编号步骤
                    step_lines = re.findall(r'(\d+)[\.、]?\s*(.+?)(?=\n\d+[\.、]?|\n\n|$)', steps_text)
                    if step_lines:
                        test_case['steps'] = [step.strip() for _, step in step_lines]
                    else:
                        # 按行分割，移除编号
                        lines = [line.strip() for line in steps_text.split('\n') if line.strip()]
                        for line in lines:
                            line = re.sub(r'^[•\-*·\d\.、]+\s*', '', line)
                            if line:
                                test_case['steps'].append(line)

                    if test_case['steps']:
                        print(f"找到操作步骤: {len(test_case['steps'])} 条")
                        break

            # 4. 解析预期结果 - 更灵活的解析
            expected_patterns = [
                r'预期结果[：:]\s*(.*?)(?===|$|测试用例|\n\n)',
                r'期望结果[：:]\s*(.*?)(?===|$|测试用例|\n\n)',
                r'结果[：:]\s*(.*?)(?===|$|测试用例|\n\n)'
            ]

            for pattern in expected_patterns:
                expected_match = re.search(pattern, case_text, re.DOTALL)
                if expected_match:
                    expected_text = expected_match.group(1)
                    # 提取编号结果
                    result_lines = re.findall(r'(\d+)[\.、]?\s*(.+?)(?=\n\d+[\.、]?|\n\n|$)', expected_text)
                    if result_lines:
                        test_case['expectedResults'] = [result.strip() for _, result in result_lines]
                    else:
                        # 按行分割，移除编号
                        lines = [line.strip() for line in expected_text.split('\n') if line.strip()]
                        for line in lines:
                            line = re.sub(r'^[•\-*·\d\.、]+\s*', '', line)
                            if line:
                                test_case['expectedResults'].append(line)

                    if test_case['expectedResults']:
                        print(f"找到预期结果: {len(test_case['expectedResults'])} 条")
                        break

            # 如果没有找到步骤，尝试从整个文本中提取
            if not test_case['steps']:
                # 查找所有可能包含步骤的行
                lines = [line.strip() for line in case_text.split('\n') if line.strip()]
                steps_started = False
                for line in lines:
                    # 跳过标题行
                    if line == test_case['title']:
                        continue

                    # 检测步骤开始
                    if any(keyword in line for keyword in ['步骤', '操作', '1.', '第一步', '1、']):
                        steps_started = True

                    if steps_started:
                        # 移除编号
                        line = re.sub(r'^[•\-*·\d\.、]+\s*', '', line)
                        if line and line not in test_case['preconditions']:
                            # 判断是否是预期结果
                            if any(keyword in line for keyword in ['预期', '结果', '应该', '系统']):
                                test_case['expectedResults'].append(line)
                            else:
                                test_case['steps'].append(line)

            # 检查是否有效
            if test_case['title'] and (test_case['steps'] or test_case['expectedResults']):
                # 清理数据
                test_case['title'] = test_case['title'].replace('###', '').replace('**', '').replace('标题:',
                                                                                                     '').replace(
                    '标题：', '').strip()

                # 如果标题太长，截断
                if len(test_case['title']) > 100:
                    test_case['title'] = test_case['title'][:100] + '...'

                test_cases.append(test_case)
                print(f"✓ 成功解析用例: {test_case['title']}")
            else:
                print(f"✗ 无法解析用例: {case_text[:50]}...")

        print(f"\n解析完成，共 {len(test_cases)} 个有效测试用例")
        return test_cases

    def calculate_semantic_similarity(self, text1, text2, volc_client):
        """调用AI API计算两个文本的语义相似度"""
        try:
            return volc_client.calculate_semantic_similarity(text1, text2)
        except:
            return 0.5

    def evaluate_test_cases(self, ai_cases, volc_client=None):
        """评估测试用例质量（原有的评估方法）"""
        if not ai_cases:
            return self._get_empty_evaluation_result()

        # 统计用例类型
        boundary_count = 0
        normal_count = 0
        exception_count = 0

        for case in ai_cases:
            case_type = self.classify_test_case(case)
            if case_type == 'boundary':
                boundary_count += 1
            elif case_type == 'exception':
                exception_count += 1
            else:
                normal_count += 1

        # 计算功能覆盖度
        found_keywords = set()
        for case in ai_cases:
            text = case['title'] + ' ' + ' '.join(case['steps'])
            for keyword in self.test_keywords:
                if keyword in text:
                    found_keywords.add(keyword)

        coverage = len(found_keywords) / len(self.test_keywords) if self.test_keywords else 0

        # 计算冗余度（简化版）
        redundancy = self._calculate_redundancy(ai_cases)

        # 语义相似度（简化版）
        semantic_similarity = min(coverage * 0.9, 0.95)  # 基于覆盖率估算

        # 综合评分
        overall_score = self._calculate_overall_score(coverage, semantic_similarity, redundancy,
                                                      boundary_count, normal_count, exception_count)

        return {
            'function_coverage': round(coverage, 4),
            'semantic_similarity': round(semantic_similarity, 4),
            'redundancy': round(redundancy, 4),
            'overall_score': round(overall_score, 4),
            'ai_case_count': len(ai_cases),
            'boundary_case_count': boundary_count,
            'normal_case_count': normal_count,
            'exception_case_count': exception_count,
            'quality_advice': self.generate_quality_advice(boundary_count, normal_count, exception_count),
            'has_standard_cases': False
        }

    def _get_empty_evaluation_result(self):
        """获取空评估结果"""
        return {
            'function_coverage': 0,
            'semantic_similarity': 0,
            'redundancy': 0,
            'overall_score': 0,
            'ai_case_count': 0,
            'boundary_case_count': 0,
            'normal_case_count': 0,
            'exception_case_count': 0,
            'quality_advice': "未生成测试用例",
            'has_standard_cases': False
        }

    def _calculate_redundancy(self, ai_cases):
        """基于 Jaccard 的真实冗余度检测"""
        if len(ai_cases) <= 1:
            return 0

        def case_to_set(c):
            text = c["title"] + " " + " ".join(c["steps"][:2])
            text = text.lower()
            words = [w for w in re.split(r'[\W_]+', text) if w]
            return set(words)

        sets = [case_to_set(c) for c in ai_cases]

        total_pairs = 0
        redundant_pairs = 0

        for i in range(len(sets)):
            for j in range(i + 1, len(sets)):
                s1, s2 = sets[i], sets[j]
                if not s1 or not s2:
                    continue

                jaccard = len(s1 & s2) / len(s1 | s2)

                if jaccard > 0.65:
                    redundant_pairs += 1

                total_pairs += 1

        return redundant_pairs / total_pairs if total_pairs else 0

    def _calculate_overall_score(self, coverage, similarity, redundancy, boundary, normal, exception):
        """计算综合评分"""
        total = boundary + normal + exception
        if total == 0:
            return 0

        # 分布评分
        distribution_score = 0
        if boundary / total >= 0.2 and boundary / total <= 0.4:
            distribution_score = 1.0
        elif boundary / total >= 0.15 and boundary / total <= 0.45:
            distribution_score = 0.8
        else:
            distribution_score = 0.5

        coverage_score = min(coverage, 1.0)
        similarity_score = min(similarity, 1.0)
        redundancy_score = 1 - min(redundancy, 1.0)

        # 权重：覆盖度40%，语义相似度30%，分布20%，冗余度10%
        return (coverage_score * 0.4 + similarity_score * 0.3 +
                redundancy_score * 0.3) #distribution_score * 0.2 +

    def generate_quality_advice(self, boundary_count, normal_count, exception_count):
        """生成质量建议（无标准答案时）"""
        advice = []
        total = boundary_count + normal_count + exception_count

        if total == 0:
            return "未生成测试用例"

        boundary_percent = boundary_count / total
        normal_percent = normal_count / total
        exception_percent = exception_count / total

        if boundary_percent < 0.2:
            advice.append(f"边界条件测试偏少({boundary_count}/{total})")
        elif boundary_percent > 0.4:
            advice.append(f"边界条件测试偏多({boundary_count}/{total})")

        if normal_percent < 0.3:
            advice.append(f"正常流程测试偏少({normal_count}/{total})")

        if exception_percent < 0.2:
            advice.append(f"异常情况测试偏少({exception_count}/{total})")

        if not advice:
            advice.append(f"测试分布合理(边界:{boundary_count}, 正常:{normal_count}, 异常:{exception_count})")

        return '；'.join(advice)

    def build_enhanced_prompt(self, prd_content):
        prompt = f"""
    你是一个专业的测试工程师。请分析以下PRD文档并生成全面的测试用例，特别注意边界条件。

    PRD内容：
    {prd_content}

    重要要求：
    1. 必须生成包含正常流程、异常流程和边界条件的测试用例
    2. 每个测试用例必须包含完整四部分，使用以下**严格格式**：

       标题：简洁描述测试场景
       前置条件：测试前的系统状态
       操作步骤：
       1. 第一步操作
       2. 第二步操作
       3. ...
       预期结果：
       1. 第一个预期结果
       2. 第二个预期结果
       3. ...

    3. 必须严格按照上面的格式，使用中文冒号（：）
    4. 测试用例要详细、具体、可执行
    5. 确保覆盖PRD中的所有功能点和业务规则
    6. 特别关注：最小/最大值、刚好/差一点、时间边界、计数边界
    7. 至少生成17个测试用例

    格式示例：
    标题：用户名不存在的登录测试
    前置条件：用户账号不存在
    操作步骤：
    1. 输入不存在的用户名
    2. 输入密码
    3. 输入验证码
    4. 点击登录按钮
    预期结果：
    1. 系统提示"用户名或密码错误"
    2. 停留在登录页面

    每个测试用例用三个等号（===）分隔

    请生成详细测试用例，特别注意边界条件：
    """
        return prompt

    def classify_test_case(self, test_case):
        """分类测试用例类型：边界条件、异常情况、正常流程"""
        title = test_case['title'].lower()

        # 改进边界条件判断：包含数字的关键词
        boundary_patterns = [
            r'最小',  # 匹配："最小密码"、"最小值"、"输入最小"
            r'最大',  # 匹配："最大长度"、"最大值"
            r'刚',  # 匹配："刚好6位"、"时间刚好"
            r'等于',  # 匹配："等于0"、"结果等于"
            r'边界',  # 匹配："边界测试"、"边界值"
            r'临界',  # 匹配："临界点"、"临界值"
            r'极限',  # 匹配："极限测试"、"极限值"
            r'边缘',  # 匹配："边缘情况"、"边缘值"
            r'\d+次',  # 匹配："5次失败"、"3次尝试"
            r'\d+分钟',  # 匹配："5分钟"、"30分钟"
            r'\d+小时',  # 匹配："2小时"、"24小时"
            r'\d+天',  # 匹配："7天"、"30天"
            r'刚好\d+',  # 匹配："刚好6"、"刚好100"
            r'最大\d+',  # 匹配："最大10"、"最大100"
            r'最小\d+',  # 匹配："最小6"、"最小1"
            r'上限',  # 匹配："上限值"、"超过上限"
            r'下限',  # 匹配："下限值"、"低于下限"
            r'超过',  # 匹配："超过限制"、"超过最大值"
            r'不足'  # 匹配："不足6位"、"数量不足"
            r'比.*大1',  # 对应前端的 /比.*大1/
            r'比.*小1',  # 对应前端的 /比.*小1/
            r'小于',  # 对应前端的 /小于/
            r'大于',  # 对应前端的 /大于/
            r'少于',  # 对应前端的 /少于/
            r'多于',  # 对应前端的 /多于/
            r'不低于',  # 对应前端的 /不低于/
            r'不高于',  # 对应前端的 /不高于/
            r'不超过',  # 对应前端的 /不超过/
            r'不少于',  # 对应前端的 /不少于/
            r'不等于'  # 对应前端的 /不等于/
        ]

        import re
        for pattern in boundary_patterns:
            if re.search(pattern, title):
                return 'boundary'


        # 检查是否为异常情况
        for keyword in self.exception_keywords:
            if keyword in title:
                return 'exception'

        # 默认归类为正常流程
        return 'normal'

    def evaluate_with_standard_cases(self, ai_cases, standard_cases, volc_client):
        """使用标准测试用例进行评估 - 完整优化版"""
        if not standard_cases:
            return self.evaluate_test_cases(ai_cases, volc_client)

        if not ai_cases:
            return self._get_empty_standard_evaluation_result(len(standard_cases))

        # 统计用例类型
        boundary_count = 0
        normal_count = 0
        exception_count = 0

        for case in ai_cases:
            case_type = self.classify_test_case(case)
            if case_type == 'boundary':
                boundary_count += 1
            elif case_type == 'exception':
                exception_count += 1
            else:
                normal_count += 1

        # 1. 使用增强匹配算法
        matched_standard = 0
        match_details = []
        ai_matched_indices = set()

        for std_idx, std_case in enumerate(standard_cases):
            best_match_score = 0
            best_ai_idx = -1

            for ai_idx, ai_case in enumerate(ai_cases):
                if ai_idx in ai_matched_indices:
                    continue

                score = self._enhanced_match_score(ai_case, std_case)

                if score > best_match_score:
                    best_match_score = score
                    best_ai_idx = ai_idx

            # 降低匹配阈值以提高匹配率
            if best_match_score >= 0.5 and best_ai_idx != -1:
                ai_matched_indices.add(best_ai_idx)
                matched_standard += 1
                match_details.append({
                    'standard_case': std_case['title'],
                    'matched_ai_case': ai_cases[best_ai_idx]['title'],
                    'similarity': best_match_score,
                    'match_type': 'enhanced'
                })

        function_coverage = matched_standard / len(standard_cases) if standard_cases else 0

        # 2. 语义相似度计算（针对未匹配的用例）
        semantic_scores = []
        unmatched_std_indices = []

        for std_idx, std_case in enumerate(standard_cases):
            is_matched = False
            for match in match_details:
                if match['standard_case'] == std_case['title']:
                    semantic_scores.append(match['similarity'])
                    is_matched = True
                    break

            if not is_matched:
                unmatched_std_indices.append(std_idx)

        # 对于未匹配的标准用例，使用AI进行语义相似度计算
        if unmatched_std_indices and ai_cases:
            # 抽样计算以避免过多API调用
            import random
            sample_size = min(3, len(unmatched_std_indices), len(ai_cases))

            if sample_size > 0:
                sampled_std = random.sample(unmatched_std_indices, sample_size)
                sampled_ai = random.sample(range(len(ai_cases)), sample_size)

                for std_idx, ai_idx in zip(sampled_std, sampled_ai):
                    std_case = standard_cases[std_idx]
                    ai_case = ai_cases[ai_idx]

                    std_text = self._get_case_summary(std_case)
                    ai_text = self._get_case_summary(ai_case)

                    try:
                        similarity = volc_client.calculate_semantic_similarity(std_text, ai_text)
                        semantic_scores.append(similarity)
                    except:
                        semantic_scores.append(0.3)  # 默认值

        semantic_similarity = sum(semantic_scores) / len(semantic_scores) if semantic_scores else 0

        # 3. 冗余度计算
        redundancy = self._calculate_redundancy(ai_cases)

        # 4. 综合评分计算
        overall_score = self._calculate_standard_overall_score(
            function_coverage,
            semantic_similarity,
            redundancy,
            boundary_count,
            normal_count,
            exception_count
        )

        # 5. 计算冗余AI用例（过于相似的AI用例）
        redundant_ai_cases = self._find_redundant_ai_cases(ai_cases)

        return {
            'function_coverage': round(function_coverage, 4),
            'semantic_similarity': round(semantic_similarity, 4),
            'redundancy': round(redundancy, 4),
            'overall_score': round(overall_score, 4),
            'ai_case_count': len(ai_cases),
            'boundary_case_count': boundary_count,
            'normal_case_count': normal_count,
            'exception_case_count': exception_count,
            'standard_case_count': len(standard_cases),
            'matched_standard_cases': matched_standard,
            'redundant_ai_cases': redundant_ai_cases,
            'quality_advice': self._generate_standard_advice(
                function_coverage,
                semantic_similarity,
                redundancy,
                matched_standard,
                len(standard_cases),
                boundary_count,
                normal_count,
                exception_count
            ),
            'match_details': match_details,
            'has_standard_cases': True
        }

    def _enhanced_match_score(self, ai_case, std_case):
        """增强的匹配评分方法 - 多维度匹配"""
        scores = []

        # 1. 标题相似度（40%权重）
        title_score = self._fuzzy_text_match(ai_case['title'], std_case['title'])
        scores.append(title_score * 0.4)

        # 2. 步骤相似度（40%权重）
        steps_score = self._compare_steps_similarity(ai_case['steps'], std_case['steps'])
        scores.append(steps_score * 0.4)

        # 3. 预期结果相似度（20%权重）
        expected_score = self._compare_expected_results(
            ai_case['expectedResults'],
            std_case['expectedResults']
        )
        scores.append(expected_score * 0.2)

        total_score = sum(scores)

        # 4. 特殊奖励：如果标题包含相同的关键词
        if self._has_common_keywords(ai_case['title'], std_case['title']):
            total_score = min(1.0, total_score + 0.1)  # 最多加0.1分

        return total_score

    def _fuzzy_text_match(self, text1, text2):
        """模糊文本匹配"""
        import difflib

        if not text1 or not text2:
            return 0.0

        # 清理文本：转换为小写，移除标点符号
        def clean_text(text):
            import re
            text = text.lower()
            # 移除标点符号，保留中英文和数字
            text = re.sub(r'[^\w\u4e00-\u9fff\s]', '', text)
            # 移除多余空格
            text = re.sub(r'\s+', ' ', text).strip()
            return text

        text1_clean = clean_text(text1)
        text2_clean = clean_text(text2)

        # 如果清理后的文本为空，返回0
        if not text1_clean or not text2_clean:
            return 0.0

        # 使用SequenceMatcher计算相似度
        return difflib.SequenceMatcher(None, text1_clean, text2_clean).ratio()

    def _compare_steps_similarity(self, steps1, steps2):
        """比较步骤相似度"""
        if not steps1 or not steps2:
            return 0.0

        # 将步骤转换为字符串进行比较
        steps1_text = ' '.join(steps1).lower()
        steps2_text = ' '.join(steps2).lower()

        # 如果步骤文本完全一致
        if steps1_text == steps2_text:
            return 1.0

        # 计算Jaccard相似度
        words1 = set(steps1_text.split())
        words2 = set(steps2_text.split())

        if not words1 or not words2:
            return 0.0

        intersection = len(words1 & words2)
        union = len(words1 | words2)

        return intersection / union if union > 0 else 0.0

    def _compare_expected_results(self, expected1, expected2):
        """比较预期结果相似度"""
        if not expected1 or not expected2:
            return 0.0

        # 取第一个预期结果进行比较
        result1 = expected1[0] if expected1 else ""
        result2 = expected2[0] if expected2 else ""

        if not result1 or not result2:
            return 0.0

        # 简化比较：检查是否包含相同的关键结果词
        result_keywords = ['成功', '失败', '错误', '提示', '锁定', '超时', '登录', '验证']

        def extract_keywords(text):
            keywords = []
            for keyword in result_keywords:
                if keyword in text:
                    keywords.append(keyword)
            return set(keywords)

        keywords1 = extract_keywords(result1)
        keywords2 = extract_keywords(result2)

        if not keywords1 and not keywords2:
            return 0.5  # 如果没有关键词，返回中等相似度

        if not keywords1 or not keywords2:
            return 0.0

        # 计算关键词重叠度
        intersection = len(keywords1 & keywords2)
        union = len(keywords1 | keywords2)

        return intersection / union if union > 0 else 0.0

    def _has_common_keywords(self, title1, title2):
        """检查标题是否包含相同的关键词"""
        test_keywords = {
            '登录', '注册', '验证', '密码', '用户名', '验证码',
            '边界', '异常', '错误', '成功', '失败', '锁定',
            '超时', '长度', '格式', '邮箱', '连续', '会话'
        }

        def extract_keywords(title):
            found = set()
            for keyword in test_keywords:
                if keyword in title:
                    found.add(keyword)
            return found

        keywords1 = extract_keywords(title1)
        keywords2 = extract_keywords(title2)

        # 如果有关键词交集，返回True
        return len(keywords1 & keywords2) > 0

    def _get_case_summary(self, case):
        """获取测试用例的摘要文本（用于语义相似度计算）"""
        # 组合关键信息，限制长度
        summary = f"标题:{case['title']}"

        if case['steps']:
            # 只取前2个步骤
            steps_text = ' '.join(case['steps'][:2])
            summary += f" 步骤:{steps_text}"

        if case['expectedResults']:
            # 只取第一个预期结果
            summary += f" 预期:{case['expectedResults'][0]}"

        return summary[:300]  # 限制长度

    def _find_redundant_ai_cases(self, ai_cases):
        """找出过于相似的AI测试用例"""
        if len(ai_cases) <= 1:
            return 0

        redundant_count = 0
        checked_pairs = set()

        for i in range(len(ai_cases)):
            for j in range(i + 1, len(ai_cases)):
                pair_key = tuple(sorted([i, j]))

                if pair_key in checked_pairs:
                    continue

                score = self._enhanced_match_score(ai_cases[i], ai_cases[j])
                if score > 0.7:  # 如果两个AI用例相似度超过70%，认为是冗余的
                    redundant_count += 1

                checked_pairs.add(pair_key)

        return redundant_count

    def _calculate_standard_overall_score(self, coverage, similarity, redundancy,
                                          boundary_count, normal_count, exception_count):
        """计算标准评估的综合评分（优化版）"""
        # 基础评分
        coverage_score = min(coverage, 1.0)
        similarity_score = min(similarity, 1.0)
        redundancy_score = 1 - min(redundancy, 1.0)

        # 用例分布评分
        total_cases = boundary_count + normal_count + exception_count
        if total_cases > 0:
            boundary_ratio = boundary_count / total_cases
            exception_ratio = exception_count / total_cases

            # 理想分布：边界20-40%，异常20-40%
            distribution_score = 1.0
            if boundary_ratio < 0.15 or boundary_ratio > 0.45:
                distribution_score -= 0.2
            if exception_ratio < 0.15 or exception_ratio > 0.45:
                distribution_score -= 0.2
            distribution_score = max(0.3, distribution_score)  # 最低0.3分
        else:
            distribution_score = 0.0

        # 综合评分权重
        # 覆盖度: 40%, 相似度: 30%, 冗余度: 10%, 分布: 20%
        overall_score = (
                coverage_score * 0.4 +
                similarity_score * 0.3 +
                redundancy_score * 0.1 +
                distribution_score * 0.2
        )

        return overall_score

    def _generate_standard_advice(self, coverage, similarity, redundancy,
                                  matched, total_standard,
                                  boundary_count, normal_count, exception_count):
        """生成标准评估的质量建议（优化版）"""
        advice = []

        # 覆盖度建议
        coverage_percent = coverage * 100
        if coverage_percent < 60:
            missing = total_standard - matched
            advice.append(f"标准用例覆盖不足({matched}/{total_standard})，建议增加缺失场景")
        elif coverage_percent < 80:
            advice.append(f"标准用例覆盖中等({matched}/{total_standard})")
        else:
            advice.append(f"标准用例覆盖良好({matched}/{total_standard})")

        # 相似度建议
        similarity_percent = similarity * 100
        if similarity_percent < 60:
            advice.append("语义匹配度较低，AI用例与标准答案差异较大")
        elif similarity_percent < 80:
            advice.append("语义匹配度中等")
        else:
            advice.append("语义匹配度良好")

        # 冗余度建议
        redundancy_percent = redundancy * 100
        if redundancy_percent > 30:
            advice.append("用例冗余度较高，存在重复测试场景")
        elif redundancy_percent > 15:
            advice.append("用例冗余度适中")
        else:
            advice.append("用例冗余度较低")

        # 分布建议
        total = boundary_count + normal_count + exception_count
        if total > 0:
            boundary_percent = boundary_count / total * 100
            normal_percent = normal_count / total * 100
            exception_percent = exception_count / total * 100

            if boundary_percent < 15:
                advice.append(f"边界测试偏少({boundary_count}/{total})")
            elif boundary_percent > 45:
                advice.append(f"边界测试偏多({boundary_count}/{total})")

            if exception_percent < 15:
                advice.append(f"异常测试偏少({exception_count}/{total})")
            elif exception_percent > 45:
                advice.append(f"异常测试偏多({exception_count}/{total})")

        if not advice:
            advice.append("测试用例质量良好")

        return '；'.join(advice)

    def _match_score(self, a, b):
        """标准用例匹配评分（标题+步骤）"""
        import difflib
        title_sim = difflib.SequenceMatcher(None, a['title'], b['title']).ratio()

        # 步骤重叠（前两步即可）
        a_steps = set(a['steps'][:2])
        b_steps = set(b['steps'][:2])
        if a_steps and b_steps:
            step_sim = len(a_steps & b_steps) / len(a_steps | b_steps)
        else:
            step_sim = 0

        return 0.7 * title_sim + 0.3 * step_sim

    def _get_simple_case_text(self, case):
        """获取简化的测试用例文本"""
        # 只取关键信息，减少token
        text = f"标题:{case['title']}"
        if case['steps']:
            text += f" 步骤:{' '.join(case['steps'][:2])}"  # 只取前2个步骤
        if case['expectedResults']:
            text += f" 预期:{case['expectedResults'][0]}"  # 只取第一个预期结果
        return text[:200]  # 限制长度

    def _get_empty_standard_evaluation_result(self, standard_count):
        """获取空的标准评估结果"""
        return {
            'function_coverage': 0,
            'semantic_similarity': 0,
            'redundancy': 0,
            'overall_score': 0,
            'ai_case_count': 0,
            'boundary_case_count': 0,
            'normal_case_count': 0,
            'exception_case_count': 0,
            'standard_case_count': standard_count,
            'matched_standard_cases': 0,
            'redundant_ai_cases': 0,
            'quality_advice': "无AI测试用例可评估",
            'match_details': [],
            'has_standard_cases': True
        }

    def convert_cases_to_csv(self, cases):
        """将测试用例转换为CSV格式"""
        csv_lines = ["测试用例标题,前置条件,操作步骤,预期结果"]

        for case in cases:
            title = f'"{case["title"]}"'
            preconditions = f'"{"; ".join(case["preconditions"])}"'
            steps = f'"{"; ".join(case["steps"])}"'
            expected_results = f'"{"; ".join(case["expectedResults"])}"'
            csv_lines.append(f"{title},{preconditions},{steps},{expected_results}")

        return "\n".join(csv_lines)


# 创建客户端和处理器实例
volc_client = VolcEngineClient()
processor = TestCaseProcessor()


@app.route('/api/generate-test-cases', methods=['POST'])
def generate_test_cases():
    """生成测试用例的主接口"""
    try:
        data = request.get_json()
        prd_content = data.get('prd_content', '')

        if not prd_content:
            return jsonify({
                'success': False,
                'error': '缺少PRD内容'
            }), 400

        print(f"收到PRD内容，长度: {len(prd_content)}")

        # 构建增强的Prompt
        prompt = processor.build_enhanced_prompt(prd_content)
        print(f"构建的Prompt长度: {len(prompt)}")

        # 调用AI生成测试用例
        ai_result = volc_client.generate_test_cases(prompt)

        if not ai_result['success']:
            return jsonify(ai_result), 500

        # 解析AI响应
        test_cases = processor.parse_ai_response(ai_result['content'])

        # 没有标准答案时的评估
        if standard_processor.cases:
            evaluation = processor.evaluate_with_standard_cases(
                test_cases,
                standard_processor.cases,
                volc_client
            )
        else:
            # 计算用例类型统计
            boundary_count = 0
            normal_count = 0
            exception_count = 0

            for case in test_cases:
                case_type = processor.classify_test_case(case)
                if case_type == 'boundary':
                    boundary_count += 1
                elif case_type == 'exception':
                    exception_count += 1
                else:
                    normal_count += 1

            evaluation = {
                'function_coverage': 0,
                'semantic_similarity': 0,
                'redundancy': 0,
                'overall_score': 0,
                'ai_case_count': len(test_cases),
                'boundary_case_count': boundary_count,  # ✅ 实际统计值
                'normal_case_count': normal_count,  # ✅ 实际统计值
                'exception_case_count': exception_count,  # ✅ 实际统计值
                'quality_advice': "请上传标准测试用例答案以获得完整质量评估",
                'has_standard_cases': False
            }
            #evaluation = processor.evaluate_test_cases(ai_cases, volc_client)


        print(f"评估完成，综合得分: {evaluation['overall_score']}")
        # 准备返回数据
        result = {
            'success': True,
            'test_cases': test_cases,
            'raw_content': ai_result['content'],
            'evaluation': evaluation,
            'csv_content': processor.convert_cases_to_csv(test_cases),
            'has_standard_cases': len(standard_processor.cases) > 0
        }

        print(f"成功生成 {len(test_cases)} 个测试用例")
        print(f"评估结果: 综合得分{evaluation['overall_score']}")

        return jsonify(result)

    except Exception as e:
        error_msg = f'生成测试用例失败: {str(e)}'
        print(error_msg)
        return jsonify({
            'success': False,
            'error': error_msg
        }), 500


@app.route('/api/evaluate-cases-only', methods=['POST'])
def evaluate_cases_only():
    """仅评估测试用例 - 修复版"""
    try:
        data = request.get_json()
        ai_cases = data.get('ai_cases', [])

        if not ai_cases:
            return jsonify({
                'success': False,
                'error': '缺少测试用例数据'
            }), 400

        print(f"收到评估请求，AI用例数量: {len(ai_cases)}")

        # 评估测试用例质量
        if standard_processor.cases:
            evaluation = processor.evaluate_with_standard_cases(
                ai_cases,
                standard_processor.cases,
                volc_client
            )
        else:
            evaluation = processor.evaluate_test_cases(ai_cases, volc_client)

        print(f"评估完成，综合得分: {evaluation['overall_score']}")

        return jsonify({
            'success': True,
            'evaluation': evaluation,
            'has_standard_cases': len(standard_processor.cases) > 0
        })

    except Exception as e:
        error_msg = f'评估失败: {str(e)}'
        print(error_msg)
        return jsonify({
            'success': False,
            'error': error_msg
        }), 500


@app.route('/api/export-cases-csv', methods=['POST'])
def export_cases_csv():
    """导出测试用例为CSV格式"""
    try:
        data = request.get_json()
        ai_cases = data.get('ai_cases', [])

        if not ai_cases:
            return jsonify({
                'success': False,
                'error': '缺少测试用例数据'
            }), 400

        csv_content = processor.convert_cases_to_csv(ai_cases)

        return jsonify({
            'success': True,
            'csv_content': csv_content,
            'filename': f'测试用例_{len(ai_cases)}个.csv'
        })

    except Exception as e:
        error_msg = f'导出失败: {str(e)}'
        print(error_msg)
        return jsonify({
            'success': False,
            'error': error_msg
        }), 500


@app.route('/health', methods=['GET'])
def health_check():
    """健康检查接口"""
    return jsonify({
        'status': 'healthy',
        'service': 'PRD测试用例生成后端(火山方舟)',
        'version': '2.0.0',
        'endpoints': [
            'POST /api/generate-test-cases - 生成测试用例',
            'POST /api/evaluate-cases-only - 评估测试用例',
            'POST /api/export-cases-csv - 导出CSV'
        ]
    })


# 添加新的API端点
@app.route('/api/upload-standard-cases', methods=['POST'])
def upload_standard_cases():
    """上传标准测试用例文件"""
    try:
        if 'file' not in request.files:
            return jsonify({
                'success': False,
                'error': '没有上传文件'
            }), 400

        file = request.files['file']

        if file.filename == '':
            return jsonify({
                'success': False,
                'error': '没有选择文件'
            }), 400

        if not allowed_file(file.filename):
            return jsonify({
                'success': False,
                'error': '不支持的文件格式，请上传CSV或Excel文件'
            }), 400

        # 保存临时文件
        filename = secure_filename(file.filename)
        file_path = os.path.join(UPLOAD_FOLDER, filename)
        file.save(file_path)

        # 加载标准测试用例
        success, message = standard_processor.load_from_file(file_path)

        # 清理临时文件
        try:
            os.remove(file_path)
        except:
            pass

        if success:
            return jsonify({
                'success': True,
                'message': message,
                'count': len(standard_processor.cases)
            })
        else:
            return jsonify({
                'success': False,
                'error': message
            }), 400

    except Exception as e:
        error_msg = f'上传失败: {str(e)}'
        print(error_msg)
        return jsonify({
            'success': False,
            'error': error_msg
        }), 500


@app.route('/api/clear-standard-cases', methods=['POST'])
def clear_standard_cases():
    """清除标准测试用例"""
    try:
        success = standard_processor.clear()
        return jsonify({
            'success': True,
            'message': '标准测试用例已清除'
        })
    except Exception as e:
        error_msg = f'清除失败: {str(e)}'
        print(error_msg)
        return jsonify({
            'success': False,
            'error': error_msg
        }), 500


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=3001, debug=True)
