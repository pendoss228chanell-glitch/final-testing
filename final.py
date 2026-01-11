import json
import os
import socket
import threading
from http import HTTPStatus
from urllib.parse import parse_qs, urlparse

HOST = '127.0.0.1'
PORT = 8080
TASKS_FILE = 'tasks.txt'

class TodoServer:
    def __init__(self):
        self.tasks = []
        self.next_id = 1
        self.lock = threading.Lock()
        self.load_tasks()
    
    def load_tasks(self):
        if os.path.exists(TASKS_FILE):
            try:
                with open(TASKS_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.tasks = data.get('tasks', [])
                    if self.tasks:
                        self.next_id = max(task['id'] for task in self.tasks) + 1
                    else:
                        self.next_id = 1
                print(f"Загружено {len(self.tasks)} задач из файла")
            except (json.JSONDecodeError, KeyError):
                print("Ошибка при чтении файла задач, начинаем с пустого списка")
                self.tasks = []
                self.next_id = 1
    
    def save_tasks(self):
        with self.lock:
            try:
                data = {'tasks': self.tasks}
                with open(TASKS_FILE, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"Ошибка при сохранении задач: {e}")
    
    def handle_request(self, client_socket):
        request_data = client_socket.recv(1024).decode('utf-8')
        
        if not request_data:
            client_socket.close()
            return
        
        lines = request_data.split('\n')
        if not lines:
            self.send_response(client_socket, 400, "Bad Request")
            return
        
        request_line = lines[0].strip().split()
        if len(request_line) < 2:
            self.send_response(client_socket, 400, "Bad Request")
            return
        
        method, path = request_line[0], request_line[1]
        
        body = ''
        if method == 'POST':
            empty_line_index = -1
            for i, line in enumerate(lines):
                if line.strip() == '':
                    empty_line_index = i
                    break
            
            if empty_line_index != -1 and empty_line_index + 1 < len(lines):
                body = '\n'.join(lines[empty_line_index + 1:])
        
        if path == '/tasks' and method == 'GET':
            self.handle_get_tasks(client_socket)
        elif path == '/tasks' and method == 'POST':
            self.handle_create_task(client_socket, body)
        elif path.startswith('/tasks/') and path.endswith('/complete') and method == 'POST':
            task_id_str = path.replace('/tasks/', '').replace('/complete', '')
            try:
                task_id = int(task_id_str)
                self.handle_complete_task(client_socket, task_id)
            except ValueError:
                self.send_response(client_socket, 400, "Bad Request")
        else:
            self.send_response(client_socket, 404, "Not Found")
        
        client_socket.close()
    
    def handle_get_tasks(self, client_socket):
        response_body = json.dumps(self.tasks, ensure_ascii=False)
        headers = (
            f"HTTP/1.1 {HTTPStatus.OK.value} {HTTPStatus.OK.phrase}\r\n"
            f"Content-Type: application/json; charset=utf-8\r\n"
            f"Content-Length: {len(response_body.encode('utf-8'))}\r\n"
            "Connection: close\r\n"
            "\r\n"
        )
        client_socket.send(headers.encode('utf-8'))
        client_socket.send(response_body.encode('utf-8'))
    
    def handle_create_task(self, client_socket, body):
        try:
            data = json.loads(body)
            title = data.get('title')
            priority = data.get('priority')
            
            if not title or not priority:
                self.send_response(client_socket, 400, "Bad Request", 
                                  json.dumps({'error': 'Title and priority are required'}))
                return
            
            if priority not in ['low', 'normal', 'high']:
                self.send_response(client_socket, 400, "Bad Request",
                                  json.dumps({'error': 'Priority must be low, normal, or high'}))
                return
            
            with self.lock:
                task = {
                    'id': self.next_id,
                    'title': title,
                    'priority': priority,
                    'isDone': False
                }
                self.tasks.append(task)
                self.next_id += 1
            
            self.save_tasks()
            
            response_body = json.dumps(task, ensure_ascii=False)
            headers = (
                f"HTTP/1.1 {HTTPStatus.OK.value} {HTTPStatus.OK.phrase}\r\n"
                f"Content-Type: application/json; charset=utf-8\r\n"
                f"Content-Length: {len(response_body.encode('utf-8'))}\r\n"
                "Connection: close\r\n"
                "\r\n"
            )
            client_socket.send(headers.encode('utf-8'))
            client_socket.send(response_body.encode('utf-8'))
            
        except json.JSONDecodeError:
            self.send_response(client_socket, 400, "Bad Request", 
                              json.dumps({'error': 'Invalid JSON format'}))
        except Exception as e:
            self.send_response(client_socket, 500, "Internal Server Error",
                              json.dumps({'error': str(e)}))
    
    def handle_complete_task(self, client_socket, task_id):
        with self.lock:
            task_found = False
            for task in self.tasks:
                if task['id'] == task_id:
                    task['isDone'] = True
                    task_found = True
                    break
        
        if task_found:
            self.save_tasks()
            self.send_response(client_socket, 200, "OK")
        else:
            self.send_response(client_socket, 404, "Not Found")
    
    def send_response(self, client_socket, status_code, status_phrase, body=''):
        headers = (
            f"HTTP/1.1 {status_code} {status_phrase}\r\n"
            f"Content-Length: {len(body.encode('utf-8'))}\r\n"
            "Connection: close\r\n"
            "\r\n"
        )
        client_socket.send(headers.encode('utf-8'))
        if body:
            client_socket.send(body.encode('utf-8'))
    
    def start(self):
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_socket.bind((HOST, PORT))
        server_socket.listen(5)
        
        print(f"Сервер запущен на http://{HOST}:{PORT}")
        print("Доступные эндпоинты:")
        print("  GET  /tasks - получение списка всех задач")
        print("  POST /tasks - создание новой задачи (требует JSON с title и priority)")
        print("  POST /tasks/<id>/complete - отметка задачи как выполненной")
        
        try:
            while True:
                client_socket, client_address = server_socket.accept()
                print(f"Новое подключение от {client_address[0]}:{client_address[1]}")
                
                client_thread = threading.Thread(
                    target=self.handle_request,
                    args=(client_socket,)
                )
                client_thread.daemon = True
                client_thread.start()
        except KeyboardInterrupt:
            print("\nОстановка сервера...")
        finally:
            server_socket.close()

if __name__ == '__main__':
    server = TodoServer()
    server.start()
