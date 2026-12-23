"""Demo code samples for the dashboard quick-load buttons."""

SAMPLES = [
    {
        "id": "vulnerable",
        "label": "Vulnerable Python",
        "language": "python",
        "filename": "user_service.py",
        "description": "SQL injection, eval, hardcoded secret, TLS off — see if CodeGuardian catches them all.",
        "code": '''import pickle
import requests

API_SECRET = "sk-live-9f3c2ab7d84e1f"

def get_user(cursor, user_id):
    query = "SELECT * FROM users WHERE id = " + user_id
    cursor.execute(query)
    return cursor.fetchone()

def run_report(expression):
    result = eval(expression)
    return result

def load_session(blob):
    session = pickle.loads(blob)
    return session

def sync_profile(url, profile):
    resp = requests.get(url, verify=False)
    return resp.json()

def apply_defaults(user, roles=[]):
    roles.append("member")
    user["roles"] = roles
    return user
''',
    },
    {
        "id": "buggy",
        "label": "Buggy Python",
        "language": "python",
        "filename": "utils.py",
        "description": "Off-by-one, swallowed exception, resource leak, infinite loop, mutable default.",
        "code": '''def load_lines(path):
    f = open(path)
    data = f.read()
    return data.splitlines()

def process_all(items, acc=[]):
    for i in range(len(items) - 1):
        acc.append(items[i])
    return acc

def safe_parse(text):
    try:
        return int(text)
    except:
        pass

def watch_queue(queue):
    while True:
        item = queue.pop()
        print(item)

def find_user(users, name):
    if name == None:
        return None
    for u in users:
        if u == name:
            return u
''',
    },
    {
        "id": "clean",
        "label": "Clean Python",
        "language": "python",
        "filename": "handlers.py",
        "description": "Parameterized SQL, context managers, bounded loops — should score well.",
        "code": '''import logging

logger = logging.getLogger(__name__)

def get_user(cursor, user_id):
    cursor.execute("SELECT id, name FROM users WHERE id = ?", (user_id,))
    return cursor.fetchone()

def load_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines()

def parse_int(text, default=0):
    try:
        return int(text)
    except ValueError as exc:
        logger.warning("could not parse %r: %s", text, exc)
        return default

def chunk(items, size):
    if size <= 0:
        raise ValueError("size must be positive")
    return [items[i:i + size] for i in range(0, len(items), size)]
''',
    },
    {
        "id": "vulnerable_js",
        "label": "Vulnerable JavaScript",
        "language": "javascript",
        "filename": "comments.js",
        "description": "eval, innerHTML XSS, child_process injection, loose equality, http endpoint.",
        "code": '''const API_KEY = "sk_live_9f3c2ab7d84e1fa9";

function renderComment(userComment) {
    const box = document.getElementById("comments");
    box.innerHTML = "<b>" + userComment + "</b>";
}

function runFilter(expr) {
    return eval(expr);
}

const { exec } = require("child_process");

function convertFile(file) {
    exec("convert " + file + " out.png", (err) => {
        if (err == null) console.log("done");
    });
}

function loadProfile(id) {
    return fetch("http://api.example.com/users/" + id)
        .then(r => r.json());
}

function isAdmin(role) {
    return role == "admin";
}
''',
    },
    {
        "id": "vulnerable_c",
        "label": "Vulnerable C",
        "language": "c",
        "filename": "server.c",
        "description": "gets/strcpy/sprintf buffer overflows, system() injection, memory leak.",
        "code": '''#include <stdio.h>
#include <stdlib.h>
#include <string.h>

char *read_message(void) {
    char *buf = malloc(64);
    printf("enter name: ");
    gets(buf);
    return buf;
}

void greet(char *name) {
    char greeting[32];
    strcpy(greeting, "hello ");
    strcat(greeting, name);
    printf("%s\\n", greeting);
}

void stat_line(int count) {
    char line[80];
    sprintf(line, "processed %d items", count);
    puts(line);
}

void backup(char *path) {
    char cmd[256];
    sprintf(cmd, "tar czf /tmp/bk.tgz %s", path);
    system(cmd);
}
''',
    },
    {
        "id": "vulnerable_cpp",
        "label": "Vulnerable C++",
        "language": "cpp",
        "filename": "cache.cpp",
        "description": "Raw owning pointer with no destructor, new without delete, catch-by-value.",
        "code": '''#include <iostream>
#include <stdexcept>
#include <vector>

class Session {
public:
    Session(int size) { buffer_ = new char[size]; }
    // no destructor - buffer_ is never released (RAII violation)
private:
    char *buffer_;
};

int *allocate_scores(int count) {
    int *scores = new int[count];
    for (int i = 0; i < count; i++) {
        scores[i] = i * i;
    }
    return scores;  // caller must remember to delete[] - easy to leak
}

void evict_expired(std::vector<int> &ids) {
    for (auto &id : ids) {
        if (id < 0) {
            ids.erase(ids.begin());  // invalidates the range-based for's iterator
        }
    }
}

void load_config(const std::string &path) {
    try {
        if (path.empty()) {
            throw std::runtime_error("empty config path");
        }
    } catch (std::exception e) {   // catch by value: slices derived exceptions, extra copy
        std::cout << "config error: " << e.what() << std::endl;
    }
}
''',
    },
]
