import json
import os
import random
import urllib.error
import urllib.request

DEMO_BANK = {
    "dbms": [
        {
            "topic": "Normalization",
            "question": "Which normal form eliminates transitive dependencies of non-prime attributes on a candidate key?",
            "options": ["1NF", "2NF", "3NF", "UNF"],
            "correct_index": 2,
            "explanation": "Third Normal Form (3NF) removes transitive dependencies so every non-prime attribute depends directly on the superkey.",
        },
        {
            "topic": "Normalization",
            "question": "A relation is in BCNF if for every non-trivial functional dependency X -> Y:",
            "options": ["Y is a prime attribute", "X is a superkey", "X is a subset of Y", "Y is a candidate key"],
            "correct_index": 1,
            "explanation": "Boyce-Codd Normal Form (BCNF) strictly requires the determinant X of every non-trivial FD X -> Y to be a superkey.",
        },
        {
            "topic": "ACID & Transactions",
            "question": "Which ACID property guarantees that either all operations of a transaction complete or none are applied?",
            "options": ["Consistency", "Isolation", "Durability", "Atomicity"],
            "correct_index": 3,
            "explanation": "Atomicity ensures 'all-or-nothing' execution: if any step fails, the entire transaction rolls back.",
        },
        {
            "topic": "ACID & Transactions",
            "question": "Which concurrency anomaly occurs when a transaction reads uncommitted data written by another active transaction?",
            "options": ["Dirty Read", "Lost Update", "Phantom Read", "Deadlock"],
            "correct_index": 0,
            "explanation": "A Dirty Read happens when Transaction T2 reads a value modified by T1 before T1 commits (and T1 may later abort).",
        },
        {
            "topic": "SQL & Joins",
            "question": "Which SQL clause is used to filter grouped rows after aggregate functions are computed?",
            "options": ["WHERE", "HAVING", "ORDER BY", "DISTINCT"],
            "correct_index": 1,
            "explanation": "WHERE filters individual rows before grouping, whereas HAVING filters groups created by GROUP BY.",
        },
        {
            "topic": "SQL & Joins",
            "question": "What does a LEFT OUTER JOIN return when there is no matching row in the right table?",
            "options": [
                "Drops the left table row",
                "Throws a constraint error",
                "Includes the left row with NULLs for right columns",
                "Duplicates the previous row",
            ],
            "correct_index": 2,
            "explanation": "LEFT OUTER JOIN preserves all rows from the left table and fills unmatched right-table columns with NULL.",
        },
        {
            "topic": "Indexing & B+ Trees",
            "question": "Why are B+ Trees preferred over standard B-Trees for database range queries?",
            "options": [
                "B+ Trees do not require balancing",
                "All data pointers are in linked leaf nodes",
                "B+ Trees only store integer keys",
                "B+ Trees use O(1) hashing at every node",
            ],
            "correct_index": 1,
            "explanation": "In a B+ Tree, leaf nodes hold all data pointers and are linked sequentially, making range scans very fast.",
        },
        {
            "topic": "Indexing & B+ Trees",
            "question": "Which index type maintains the physical storage order of rows in a table?",
            "options": ["Clustered Index", "Secondary Index", "Bitmap Index", "Hash Index"],
            "correct_index": 0,
            "explanation": "A Clustered Index determines the physical order of data rows on disk, so a table can have only one clustered index.",
        },
        {
            "topic": "ER Model & Keys",
            "question": "A minimal superkey that uniquely identifies each tuple in a relation is called a:",
            "options": ["Foreign Key", "Candidate Key", "Partial Key", "Composite Attribute"],
            "correct_index": 1,
            "explanation": "A Candidate Key is a superkey with no redundant attributes (minimal superkey).",
        },
        {
            "topic": "ER Model & Keys",
            "question": "Referential integrity in relational databases is enforced using:",
            "options": ["Primary Keys", "Check Constraints", "Foreign Keys", "Views"],
            "correct_index": 2,
            "explanation": "A Foreign Key ensures every non-null value in the referencing column matches an existing primary/unique key in the parent table.",
        },
        {
            "topic": "Concurrency Control",
            "question": "Strict Two-Phase Locking (Strict 2PL) prevents cascading aborts by:",
            "options": [
                "Releasing all shared locks immediately",
                "Holding exclusive locks until commit or abort",
                "Disabling write operations",
                "Using timestamps instead of locks",
            ],
            "correct_index": 1,
            "explanation": "Strict 2PL holds all exclusive (write) locks until the transaction commits or aborts, preventing other transactions from reading uncommitted writes.",
        },
        {
            "topic": "Query Optimization",
            "question": "In relational algebra, which operation selects specific columns from a relation?",
            "options": ["Selection (sigma)", "Projection (pi)", "Cartesian Product (x)", "Union (U)"],
            "correct_index": 1,
            "explanation": "Projection (pi) picks a subset of columns/attributes, whereas Selection (sigma) filters rows.",
        },
    ],
    "os": [
        {
            "topic": "CPU Scheduling",
            "question": "Which CPU scheduling algorithm can suffer from starvation for long processes?",
            "options": ["Round Robin", "FCFS", "Shortest Job First (SJF)", "FIFO"],
            "correct_index": 2,
            "explanation": "SJF (and Priority Scheduling) can starve long processes if shorter jobs keep arriving continuously.",
        },
        {
            "topic": "CPU Scheduling",
            "question": "Which scheduling algorithm is specifically designed for time-sharing systems?",
            "options": ["First-Come, First-Served", "Round Robin", "Shortest Remaining Time", "Non-preemptive Priority"],
            "correct_index": 1,
            "explanation": "Round Robin assigns a fixed time quantum to each ready process in circular order, ensuring fair response times.",
        },
        {
            "topic": "Deadlocks",
            "question": "Which of the following is NOT one of the four Coffman conditions for deadlock?",
            "options": ["Mutual Exclusion", "Hold and Wait", "Preemption", "Circular Wait"],
            "correct_index": 2,
            "explanation": "Deadlock requires 'No Preemption' (along with Mutual Exclusion, Hold and Wait, and Circular Wait).",
        },
        {
            "topic": "Deadlocks",
            "question": "Banker's Algorithm is used for:",
            "options": ["Deadlock Detection", "Deadlock Avoidance", "CPU Dispatching", "Page Replacement"],
            "correct_index": 1,
            "explanation": "Banker's Algorithm checks whether granting a resource request leaves the system in a safe state (deadlock avoidance).",
        },
        {
            "topic": "Memory Management",
            "question": "Thrashing in an operating system occurs when:",
            "options": [
                "CPU utilization reaches 100% from computation",
                "The system spends more time paging than executing",
                "Disk fragmentation exceeds 50%",
                "Two threads share a mutex",
            ],
            "correct_index": 1,
            "explanation": "Thrashing happens when processes lack enough frames, causing continuous page faults and high paging overhead.",
        },
        {
            "topic": "Memory Management",
            "question": "Which page replacement algorithm can exhibit Belady's Anomaly?",
            "options": ["LRU", "Optimal", "FIFO", "LFU"],
            "correct_index": 2,
            "explanation": "FIFO can paradoxically produce more page faults when given more physical memory frames (Belady's Anomaly).",
        },
        {
            "topic": "Process Synchronization",
            "question": "A binary semaphore initialized to 1 is commonly used to implement:",
            "options": ["Virtual Memory", "Mutual Exclusion", "Spooling", "Context Switching"],
            "correct_index": 1,
            "explanation": "A binary semaphore (mutex) initialized to 1 ensures only one thread enters the critical section at a time.",
        },
        {
            "topic": "Process Synchronization",
            "question": "Which IPC mechanism allows two processes to access the exact same region of physical memory?",
            "options": ["Message Passing", "Pipes", "Shared Memory", "Sockets"],
            "correct_index": 2,
            "explanation": "Shared Memory maps a common physical memory segment into the address spaces of multiple processes for fast communication.",
        },
        {
            "topic": "Processes & Threads",
            "question": "Threads within the same process share all of the following EXCEPT:",
            "options": ["Heap memory", "Code section", "Open file descriptors", "Register set and stack"],
            "correct_index": 3,
            "explanation": "Each thread has its own execution stack, program counter, and CPU registers while sharing code, data, and heap.",
        },
        {
            "topic": "Disk & File Systems",
            "question": "An inode in a UNIX file system stores:",
            "options": ["The file's human-readable name", "File metadata and block pointers", "Only directory entries", "CPU scheduling queues"],
            "correct_index": 1,
            "explanation": "An inode stores permissions, owner, size, timestamps, and pointers to data blocks (filenames are stored in directory entries).",
        },
    ],
    "dsa": [
        {
            "topic": "Trees & Graphs",
            "question": "What is the worst-case time complexity of searching in a balanced Binary Search Tree (e.g., AVL Tree)?",
            "options": ["O(1)", "O(log n)", "O(n)", "O(n log n)"],
            "correct_index": 1,
            "explanation": "An AVL tree keeps its height O(log n), guaranteeing O(log n) worst-case search, insertion, and deletion.",
        },
        {
            "topic": "Trees & Graphs",
            "question": "Which graph traversal algorithm uses a Queue data structure?",
            "options": ["Depth-First Search (DFS)", "Breadth-First Search (BFS)", "Prim's Algorithm", "Topological Sort via Recursion"],
            "correct_index": 1,
            "explanation": "BFS explores neighbors level-by-level using a FIFO queue.",
        },
        {
            "topic": "Sorting & Searching",
            "question": "Which sorting algorithm has O(n log n) worst-case time complexity and is stable?",
            "options": ["Quick Sort", "Heap Sort", "Merge Sort", "Selection Sort"],
            "correct_index": 2,
            "explanation": "Merge Sort guarantees O(n log n) in best, average, and worst cases and preserves relative order of equal elements.",
        },
        {
            "topic": "Sorting & Searching",
            "question": "Binary Search requires the input array to be:",
            "options": ["Stored in a linked list", "Sorted", "Of prime length", "Contain only positive integers"],
            "correct_index": 1,
            "explanation": "Binary Search halves the search space by comparing the middle element, which only works on sorted random-access sequences.",
        },
        {
            "topic": "Stacks & Queues",
            "question": "Which data structure is used to evaluate postfix (Reverse Polish) expressions?",
            "options": ["Queue", "Stack", "Hash Table", "Min-Heap"],
            "correct_index": 1,
            "explanation": "Operands are pushed onto a Stack and popped when an operator is encountered.",
        },
        {
            "topic": "Dynamic Programming",
            "question": "The two key properties required for Dynamic Programming to apply are:",
            "options": [
                "Greedy choice and sorting",
                "Overlapping subproblems and optimal substructure",
                "Recursion and backtracking",
                "Hashing and memoization only",
            ],
            "correct_index": 1,
            "explanation": "DP solves problems with optimal substructure by caching results of overlapping subproblems.",
        },
        {
            "topic": "Hashing",
            "question": "What is the average-case lookup time complexity of a well-sized Hash Table?",
            "options": ["O(1)", "O(log n)", "O(n)", "O(n^2)"],
            "correct_index": 0,
            "explanation": "With a good hash function and low load factor, hash table lookups take O(1) expected time.",
        },
        {
            "topic": "Heaps",
            "question": "In a Min-Heap represented as an array (0-indexed), the parent of node at index i is at:",
            "options": ["(i - 1) // 2", "2 * i + 1", "i // 2", "2 * i"],
            "correct_index": 0,
            "explanation": "For 0-based array indexing, children are at 2i+1 and 2i+2, so the parent is at (i - 1) // 2.",
        },
        {
            "topic": "Shortest Paths",
            "question": "Dijkstra's shortest path algorithm fails when the graph contains:",
            "options": ["Cycles", "Disconnected components", "Negative edge weights", "Directed edges"],
            "correct_index": 2,
            "explanation": "Dijkstra's greedy relaxation assumes edge weights are non-negative; negative edges require Bellman-Ford.",
        },
        {
            "topic": "Linked Lists",
            "question": "Detecting a cycle in a singly linked list in O(1) extra space is best done using:",
            "options": ["Merge Sort", "Floyd's Tortoise and Hare pointers", "Binary Search", "Depth-First Stack"],
            "correct_index": 1,
            "explanation": "Floyd's cycle-finding algorithm uses slow and fast pointers to detect a cycle in O(n) time and O(1) space.",
        },
    ],
    "cn": [
        {
            "topic": "OSI & TCP/IP Model",
            "question": "Which OSI layer is responsible for logical addressing (IP) and routing packets across networks?",
            "options": ["Data Link Layer", "Network Layer", "Transport Layer", "Session Layer"],
            "correct_index": 1,
            "explanation": "The Network Layer (Layer 3) handles IP addressing and packet routing between networks.",
        },
        {
            "topic": "TCP & UDP",
            "question": "How many packets are exchanged during a standard TCP connection establishment?",
            "options": ["Two-way handshake", "Three-way handshake (SYN, SYN-ACK, ACK)", "Four-way handshake", "Single SYN packet"],
            "correct_index": 1,
            "explanation": "TCP uses a 3-way handshake (SYN -> SYN-ACK -> ACK) to synchronize sequence numbers and establish a reliable connection.",
        },
        {
            "topic": "TCP & UDP",
            "question": "Which protocol is connectionless and commonly used for DNS queries and live video streaming?",
            "options": ["TCP", "UDP", "HTTP/2", "FTP"],
            "correct_index": 1,
            "explanation": "UDP provides low-overhead, connectionless datagram delivery without handshake or retransmission delays.",
        },
        {
            "topic": "IP Addressing",
            "question": "How many usable host addresses are available in a /24 IPv4 subnet?",
            "options": ["256", "254", "255", "128"],
            "correct_index": 1,
            "explanation": "A /24 subnet has 2^8 = 256 addresses; subtracting network and broadcast addresses leaves 254 usable host IPs.",
        },
        {
            "topic": "DNS & HTTP",
            "question": "Which HTTP status code indicates that a resource was successfully created on the server?",
            "options": ["200 OK", "201 Created", "301 Moved Permanently", "404 Not Found"],
            "correct_index": 1,
            "explanation": "201 Created confirms that the request succeeded and resulted in a new resource being created.",
        },
        {
            "topic": "Congestion Control",
            "question": "In TCP Congestion Control, Slow Start increases the congestion window (cwnd):",
            "options": ["Linearly by 1 MSS per RTT", "Exponentially per RTT until ssthresh", "Randomly", "It decreases cwnd by half"],
            "correct_index": 1,
            "explanation": "During Slow Start, cwnd doubles every Round-Trip Time (exponential growth) until reaching ssthresh.",
        },
        {
            "topic": "Data Link Layer",
            "question": "Which protocol resolves an IPv4 address to its corresponding MAC address on a local network?",
            "options": ["DNS", "DHCP", "ARP", "ICMP"],
            "correct_index": 2,
            "explanation": "Address Resolution Protocol (ARP) broadcasts on the LAN to map an IPv4 address to a hardware MAC address.",
        },
        {
            "topic": "Routing Algorithms",
            "question": "OSPF (Open Shortest Path First) uses which type of routing algorithm?",
            "options": ["Distance Vector", "Link State (Dijkstra)", "Path Vector", "Flooding"],
            "correct_index": 1,
            "explanation": "OSPF is a Link-State protocol where routers share topology maps and compute shortest paths via Dijkstra's algorithm.",
        },
        {
            "topic": "Security & TLS",
            "question": "HTTPS secures web traffic by running HTTP over:",
            "options": ["SSH", "TLS/SSL", "ICMP", "ARP"],
            "correct_index": 1,
            "explanation": "HTTPS encrypts HTTP traffic using Transport Layer Security (TLS).",
        },
        {
            "topic": "Error Detection",
            "question": "Which technique uses polynomial division to detect burst errors in transmitted frames?",
            "options": ["Parity Bit", "Cyclic Redundancy Check (CRC)", "Stop-and-Wait", "Subnetting"],
            "correct_index": 1,
            "explanation": "CRC treats frame bits as polynomials and appends the remainder of division by a generator polynomial.",
        },
    ],
    "math": [
        {
            "topic": "Eigenvalues & Eigenvectors",
            "question": "For a square matrix A, an eigenvalue lambda satisfies which characteristic equation?",
            "options": ["det(A + lambda*I) = 0", "det(A - lambda*I) = 0", "trace(A) = lambda", "A * lambda = I"],
            "correct_index": 1,
            "explanation": "Non-zero solutions to (A - lambda*I)v = 0 exist if and only if det(A - lambda*I) = 0.",
        },
        {
            "topic": "Matrix Operations",
            "question": "A square matrix A is invertible (non-singular) if and only if:",
            "options": ["Its trace is zero", "Its determinant is non-zero", "It is symmetric", "All entries are positive"],
            "correct_index": 1,
            "explanation": "An n x n matrix has an inverse iff det(A) != 0 (equivalently, it has full rank n).",
        },
        {
            "topic": "Vector Spaces",
            "question": "The dimension of the null space (kernel) of a matrix A is called its:",
            "options": ["Rank", "Nullity", "Determinant", "Eigenvalue"],
            "correct_index": 1,
            "explanation": "By the Rank-Nullity Theorem, rank(A) + nullity(A) = number of columns of A.",
        },
        {
            "topic": "Orthogonality",
            "question": "Two non-zero vectors u and v are orthogonal if their dot product is:",
            "options": ["1", "-1", "0", "||u|| * ||v||"],
            "correct_index": 2,
            "explanation": "u . v = ||u|| ||v|| cos(theta); when theta = 90 degrees, cos(90) = 0 so the dot product is 0.",
        },
        {
            "topic": "Linear Transformations",
            "question": "Which property MUST hold for a function T: V -> W to be a linear transformation?",
            "options": [
                "T(u + v) = T(u) + T(v) and T(cv) = cT(v)",
                "T(v) = v + b with b != 0",
                "T(v) = ||v||",
                "T must be invertible",
            ],
            "correct_index": 0,
            "explanation": "Linearity requires both additivity T(u+v)=T(u)+T(v) and homogeneity T(cv)=cT(v).",
        },
        {
            "topic": "Eigenvalues & Eigenvectors",
            "question": "The sum of all eigenvalues of an n x n matrix equals its:",
            "options": ["Determinant", "Rank", "Trace", "Nullity"],
            "correct_index": 2,
            "explanation": "The trace (sum of main diagonal elements) of a matrix equals the sum of its eigenvalues.",
        },
        {
            "topic": "Matrix Decomposition",
            "question": "Singular Value Decomposition (SVD) factors any m x n matrix A into:",
            "options": ["L * U", "U * Sigma * V^T", "Q * R", "P * D * P^-1"],
            "correct_index": 1,
            "explanation": "SVD decomposes any real m x n matrix as U * Sigma * V^T, where U and V are orthogonal and Sigma is diagonal.",
        },
        {
            "topic": "Systems of Equations",
            "question": "A homogeneous system Ax = 0 always has at least:",
            "options": ["No solution", "The trivial solution x = 0", "Two distinct solutions", "An infinite number of solutions"],
            "correct_index": 1,
            "explanation": "Substituting x = 0 into Ax = 0 always yields 0 = 0, so every homogeneous system is consistent.",
        },
        {
            "topic": "Rank & Basis",
            "question": "If 3 vectors in R^3 are linearly independent, they:",
            "options": ["Are always orthogonal", "Form a basis for R^3", "Have zero determinant", "Cannot span R^3"],
            "correct_index": 1,
            "explanation": "Any n linearly independent vectors in an n-dimensional space R^n automatically span R^n and form a basis.",
        },
        {
            "topic": "Symmetric Matrices",
            "question": "All eigenvalues of a real symmetric matrix are guaranteed to be:",
            "options": ["Purely imaginary", "Negative", "Real", "Equal to 1"],
            "correct_index": 2,
            "explanation": "By the Spectral Theorem, every real symmetric matrix has only real eigenvalues and orthogonal eigenvectors.",
        },
    ],
}


def _match_bank_key(subject_name):
    name = (subject_name or "").lower()
    if any(k in name for k in ("dbms", "database", "sql")):
        return "dbms"
    if any(k in name for k in ("operating", "os", "process", "kernel")):
        return "os"
    if any(k in name for k in ("dsa", "data structure", "algorithm", "algo")):
        return "dsa"
    if any(k in name for k in ("network", "cn", "tcp", "routing")):
        return "cn"
    if any(k in name for k in ("math", "algebra", "calculus", "probability", "discrete")):
        return "math"
    return None


def _build_topic_fallback_questions(subject_name, topic_titles):
    topics = [t for t in topic_titles if t] or [
        f"{subject_name} Fundamentals",
        f"{subject_name} Core Concepts",
        f"{subject_name} Applications",
        f"{subject_name} Problem Solving",
        f"{subject_name} Revision",
    ]
    templates = [
        (
            "Which study strategy builds the strongest long-term retention for '{topic}' in {subject}?",
            [
                "Passive re-reading of highlights without testing",
                "Active recall combined with spaced repetition",
                "Cramming all definitions the night before",
                "Skipping solved examples",
            ],
            1,
            "Active recall and spaced repetition force memory retrieval, strengthening retention for '{topic}'.",
        ),
        (
            "When mastering '{topic}' in {subject}, what should you do immediately after reviewing theory?",
            [
                "Solve timed practice problems and check mistakes",
                "Move on without verifying understanding",
                "Memorize page numbers",
                "Avoid writing summary notes",
            ],
            0,
            "Applying '{topic}' to practice problems exposes conceptual gaps right away.",
        ),
        (
            "Which indicator best shows you have moved '{topic}' from Weak to Strong in {subject}?",
            [
                "Scoring above 70% on mixed unseen questions",
                "Reading the chapter title twice",
                "Copying definitions verbatim",
                "Studying only easy examples",
            ],
            0,
            "Consistent 71%+ accuracy on unseen questions confirms Strong mastery of '{topic}'.",
        ),
        (
            "If your test score on '{topic}' is 40% or below, what is the recommended next step?",
            [
                "Ignore it and focus only on strong topics",
                "Schedule high-priority focused revision and re-test within 48 hours",
                "Delete the topic from your syllabus",
                "Wait until the final exam week",
            ],
            1,
            "Topics at or below 40% are flagged Weak and benefit most from high-priority spaced revision.",
        ),
        (
            "What makes a concise summary note for '{topic}' in {subject} most effective during exam prep?",
            [
                "Key formulas, edge cases, and common pitfalls",
                "Full paragraphs copied from the textbook",
                "Unlabeled diagrams without explanations",
                "Only the chapter introduction",
            ],
            0,
            "Focusing on core rules, edge cases, and mistakes turns notes into fast high-yield revision sheets.",
        ),
    ]
    questions = []
    for i in range(10):
        topic = topics[i % len(topics)]
        q_tpl, opts, correct_idx, exp_tpl = templates[i % len(templates)]
        questions.append({
            "id": i + 1,
            "topic": topic,
            "question": f"[Q{i + 1}] " + q_tpl.format(topic=topic, subject=subject_name),
            "options": list(opts),
            "correct_index": correct_idx,
            "explanation": exp_tpl.format(topic=topic, subject=subject_name),
        })
    return questions


def _try_gemini_generation(subject_name, topic_titles):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    topics_hint = ", ".join(topic_titles[:8]) if topic_titles else "core syllabus topics"
    prompt = (
        f"Generate exactly 10 multiple-choice questions for the university subject '{subject_name}' "
        f"covering topics such as: {topics_hint}. "
        "Return ONLY a JSON array of 10 objects, each with keys: "
        '"topic" (short string), "question" (string), "options" (array of 4 strings), '
        '"correct_index" (integer 0-3), "explanation" (1-2 sentence explanation).'
    )
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.0-flash:generateContent?key={api_key}"
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        items = json.loads(text)
        if not isinstance(items, list) or len(items) < 10:
            return None
        normalized = []
        for idx, item in enumerate(items[:10], start=1):
            opts = item.get("options") or []
            c_idx = int(item.get("correct_index", 0))
            if len(opts) != 4 or not (0 <= c_idx <= 3):
                return None
            normalized.append({
                "id": idx,
                "topic": str(item.get("topic") or subject_name)[:80],
                "question": str(item.get("question") or "").strip(),
                "options": [str(o) for o in opts],
                "correct_index": c_idx,
                "explanation": str(item.get("explanation") or "Review this concept in your notes.").strip(),
            })
        return normalized
    except (TimeoutError, OSError, urllib.error.URLError, KeyError, ValueError, TypeError, json.JSONDecodeError):
        return None


def generate_subject_test(subject_name, topic_titles=None, prefer_ai=True):
    topic_titles = [t.strip() for t in (topic_titles or []) if t and t.strip()]
    if prefer_ai:
        ai_questions = _try_gemini_generation(subject_name, topic_titles)
        if ai_questions:
            return ai_questions, "Gemini AI"

    bank_key = _match_bank_key(subject_name)
    if bank_key and bank_key in DEMO_BANK:
        pool = list(DEMO_BANK[bank_key])
        random.shuffle(pool)
        selected = pool[:10]
        # Pad to 10 if needed
        while len(selected) < 10:
            selected.append(pool[len(selected) % len(pool)])
        questions = []
        for idx, q in enumerate(selected, start=1):
            questions.append({
                "id": idx,
                "topic": q["topic"],
                "question": q["question"],
                "options": list(q["options"]),
                "correct_index": q["correct_index"],
                "explanation": q["explanation"],
            })
        return questions, "Demo Question Bank"

    return _build_topic_fallback_questions(subject_name, topic_titles), "Demo Question Bank"
