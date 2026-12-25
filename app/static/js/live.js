/** Show editorial dispatches separately from stream control messages. */
const LiveBlog = {
    eventSource: null,

    status(text) {
        const status = document.getElementById('live-status');
        if (status) status.textContent = text;
    },

    connect(slug) {
        this.disconnect();
        const stream = new EventSource('/live/' + encodeURIComponent(slug) + '/stream');
        this.eventSource = stream;
        stream.onopen = () => this.status('Connected. Waiting for the first update…');
        stream.onerror = () => this.status(stream.readyState === EventSource.CLOSED
            ? 'Live coverage is unavailable. Refresh to try again.'
            : 'Reconnecting to the live desk…');
        stream.onmessage = event => {
            try {
                this.handleEvent(JSON.parse(event.data));
            } catch (error) {
                console.warn('Could not display a live update', error);
            }
        };
    },

    handleEvent(data) {
        const feed = document.getElementById('live-feed');
        if (!feed || data?.type === 'connected' || typeof data?.content !== 'string' || !data.content.trim()) return;
        const update = document.createElement('article');
        update.className = 'im-live-entry';
        const header = document.createElement('header');
        const timestamp = new Date(data.timestamp);
        if (Number.isFinite(timestamp.getTime())) {
            const time = document.createElement('time');
            time.dateTime = timestamp.toISOString();
            time.textContent = timestamp.toLocaleTimeString('en-NG', {
                timeZone: 'Africa/Lagos', hour: 'numeric', minute: '2-digit'
            }) + ' WAT';
            header.append(time);
        }
        if (data.author) {
            const author = document.createElement('span');
            author.textContent = data.author;
            header.append(author);
        }
        const content = document.createElement('p');
        content.textContent = data.content;
        update.append(header, content);
        document.getElementById('live-empty')?.remove();
        feed.prepend(update);
    },

    disconnect() {
        this.eventSource?.close();
        this.eventSource = null;
    }
};
