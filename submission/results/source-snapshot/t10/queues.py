class QueueInterface:

    def __init__(self):
        self.size = 0
        self.capacity = None
        self.shifted_elements = 0
        self.copied_elements = 0
        self.resize_events = 0
        self.max_size = 0
        self.capacity_history = []

    def enqueue(self, value):
        raise NotImplementedError

    def dequeue(self):
        raise NotImplementedError

    def is_empty(self):
        return self.size == 0

    def _record_enqueue(self):
        self.size += 1
        self.max_size = max(self.max_size, self.size)


class ShiftingArrayQueue(QueueInterface):
    def __init__(self):
        super().__init__()
        self.capacity = 4
        self.data = [None] * self.capacity
        self.capacity_history = [self.capacity]

    def enqueue(self, value):
        if self.size == self.capacity:
            new_data = [None] * (2 * self.capacity)
            for index in range(self.size):
                new_data[index] = self.data[index]
                self.copied_elements += 1
            self.data = new_data
            self.capacity *= 2
            self.resize_events += 1
            self.capacity_history.append(self.capacity)
        self.data[self.size] = value
        self._record_enqueue()

    def dequeue(self):
        if self.is_empty():
            raise IndexError("queue is empty")
        value = self.data[0]
        for index in range(1, self.size):
            self.data[index - 1] = self.data[index]
            self.shifted_elements += 1
        self.size -= 1
        self.data[self.size] = None
        return value

class CircularArrayQueue(QueueInterface):
    def __init__(self):
        super().__init__()
        self.capacity = 4
        self.data = [None] * self.capacity
        self.front = 0
        self.capacity_history = [self.capacity]

    def enqueue(self, value):
        if self.size == self.capacity:
            new_data = [None] * (2 * self.capacity)
            for index in range(self.size):
                old_index = (self.front + index) % self.capacity
                new_data[index] = self.data[old_index]
                self.copied_elements += 1
            self.data = new_data
            self.capacity *= 2
            self.resize_events += 1
            self.capacity_history.append(self.capacity)
            self.front = 0
        back = (self.front + self.size) % self.capacity
        self.data[back] = value
        self._record_enqueue()

    def dequeue(self):
        if self.is_empty():
            raise IndexError("queue is empty")
        value = self.data[self.front]
        self.data[self.front] = None
        self.front = (self.front + 1) % self.capacity
        self.size -= 1
        return value

class Node:
    def __init__(self, value):
        self.value = value
        self.next = None


class LinkedListQueue(QueueInterface):
    name = "linked-list"

    def __init__(self):
        super().__init__()
        self.head = None
        self.tail = None

    def enqueue(self, value):
        node = Node(value)
        if self.tail is None:
            self.head = node
        else:
            self.tail.next = node
        self.tail = node
        self._record_enqueue()

    def dequeue(self):
        if self.is_empty():
            raise IndexError("queue is empty")
        value = self.head.value
        self.head = self.head.next
        self.size -= 1
        if self.size == 0:
            self.tail = None
        return value

class IncrementalCircularArrayQueue(QueueInterface):
    """Double the ring and migrate at most one live element per enqueue."""

    def __init__(self):
        super().__init__()
        self.capacity = 4
        self.data = [None] * self.capacity
        self.capacity_history = [self.capacity]
        self._head = 0
        self._old_data = None
        self._cursor = 0
        self._old_end = 0

    def _begin_resize(self):
        new_capacity = 2 * self.capacity
        new_data = [None] * new_capacity
        self._old_data = self.data
        self._cursor = self._head
        self._old_end = self._head + self.size
        self.data = new_data
        self.capacity = new_capacity
        self.resize_events += 1
        self.capacity_history.append(self.capacity)

    def _advance_cursor(self):
        self._cursor += 1
        if self._cursor == self._old_end:
            self._old_data = None

    def _migrate_one(self):
        old_index = self._cursor % len(self._old_data)
        self.data[self._cursor % self.capacity] = self._old_data[old_index]
        self._old_data[old_index] = None
        self.copied_elements += 1
        self._advance_cursor()

    def enqueue(self, value):
        if self.size == self.capacity:
            self._begin_resize()
        if self._old_data is not None:
            self._migrate_one()
        tail = self._head + self.size
        self.data[tail % self.capacity] = value
        self._record_enqueue()

    def dequeue(self):
        if self.is_empty():
            raise IndexError("queue is empty")
        if self._old_data is not None and self._head == self._cursor:
            index = self._head % len(self._old_data)
            value = self._old_data[index]
            self._old_data[index] = None
            self._advance_cursor()
        else:
            index = self._head % self.capacity
            value = self.data[index]
            self.data[index] = None
        self._head += 1
        self.size -= 1
        if self.size == 0:
            self._head = 0
        return value


BASELINE_QUEUES = (
    ShiftingArrayQueue,
    LinkedListQueue,
    CircularArrayQueue,
    IncrementalCircularArrayQueue,
)
