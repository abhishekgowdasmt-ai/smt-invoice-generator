// SMT Website - Client-Side Interactive Engine (Samaya Cabs style)

// --- TABS: Other Services Booking Widget ---
function switchBookingTab(serviceType) {
    const tabs = ['outstation', 'airport', 'rental'];
    
    tabs.forEach(tab => {
        const tabEl = document.getElementById(`tab-${tab}`);
        const btnEl = document.querySelector(`.pills-row button[onclick*="${tab}"]`);
        if (!tabEl) return;
        
        if (tab === serviceType) {
            tabEl.classList.add('active');
            if (btnEl) btnEl.classList.add('active');
        } else {
            tabEl.classList.remove('active');
            if (btnEl) btnEl.classList.remove('active');
        }
    });
}

// --- OUTSTATION TRIP: Toggle Return Date for Round Trip / One Way ---
function toggleReturnDate(show) {
    const returnContainer = document.getElementById('return-date-container');
    const returnInput = document.getElementById('out-return-date');
    
    if (show) {
        returnContainer.style.display = 'block';
        returnInput.required = true;
    } else {
        returnContainer.style.display = 'none';
        returnInput.required = false;
        returnInput.value = '';
    }
}

// --- AIRPORT TRIP: Adjust Location Labels ---
function setAirportLocationLabel(type) {
    const labelEl = document.getElementById('lbl-air-location');
    const inputEl = document.getElementById('air-location');
    
    if (type === 'drop') {
        labelEl.textContent = 'Drop-Off Location in City*';
        inputEl.placeholder = '📍 Address/Area in Bangalore';
    } else {
        labelEl.textContent = 'Pick-Up Location in City*';
        inputEl.placeholder = '📍 Address/Area in Bangalore';
    }
}

// --- FLEET SELECTION CONNECTIVITY ---
function selectFleetVehicle(vehicleName) {
    const isBus = vehicleName.includes('Bus') || vehicleName.includes('Urbania') || vehicleName.includes('TT');
    const targetId = isBus ? 'corporate-ets' : 'other-services';
    const formEl = document.getElementById(targetId);

    if (!formEl) {
        window.location.href = '/?vehicle=' + encodeURIComponent(vehicleName) + '#' + targetId;
        return;
    }

    if (isBus) openQuote('ets');
    else openQuote('outstation');
    formEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });

    if (isBus) {
        const details = document.getElementById('ets-details');
        if (details) details.value = `Selected Fleet Vehicle: ${vehicleName}\nPreferred Route: `;
        setTimeout(() => {
            const countInput = document.getElementById('ets-commuters');
            if (countInput) countInput.focus();
        }, 500);
        return;
    }

    switchBookingTab('outstation');
    const notes = document.getElementById('out-notes');
    if (notes && !notes.value.trim()) notes.value = `Preferred vehicle: ${vehicleName}`;
    const vehicleSelect = document.getElementById('out-vehicle');
    if (vehicleSelect) {
        const wantsSuv = /suv|innova|crysta/i.test(vehicleName);
        vehicleSelect.value = wantsSuv ? 'SUV / MUV' : 'Sedan';
    }
    setTimeout(() => {
        const pickInput = document.getElementById('out-pickup');
        if (pickInput) pickInput.focus();
    }, 500);
}

function openQuote(kind) {
    const quote = document.getElementById('quote');
    if (!quote) return false;
    const retail = kind && kind !== 'ets';
    quote.classList.add('is-open');
    quote.dataset.open = retail ? 'retail' : 'ets';
    quote.querySelectorAll('[data-quote]').forEach((btn) => {
        const key = btn.getAttribute('data-quote');
        btn.classList.toggle('is-active', retail ? key === kind : key === 'ets');
    });
    if (retail) switchBookingTab(kind);
    return true;
}

function animateCount(el, target, format, suffix) {
    if (!el) return;
    const extra = suffix || '';
    const render = (raw) => {
        if (format === 'tenth') {
            return (Math.round(raw) / 10).toFixed(1) + extra;
        }
        return String(Math.round(raw)) + extra;
    };
    const speed = 1500;
    const step = 100;
    const loops = Math.max(1, Math.ceil(speed / step));
    const increment = target / loops;
    let value = 0;
    let n = 0;
    const timer = window.setInterval(() => {
        n += 1;
        value += increment;
        if (n >= loops) {
            el.textContent = render(target);
            window.clearInterval(timer);
        } else {
            el.textContent = render(value);
        }
    }, step);
}

function initMetrics() {
    document.querySelectorAll('.metrics, .capacity').forEach((root) => {
        const cards = [...root.querySelectorAll('[data-count]')];
        if (!cards.length) return;
        let played = false;
        const play = () => {
            if (played) return;
            played = true;
            root.classList.add('is-in');
            cards.forEach((card) => {
                const el = card.querySelector('.metric-num') || (card.classList.contains('metric-num') ? card : null);
                const target = Number(card.dataset.count) || 0;
                const format = card.dataset.format || '';
                const suffix = card.dataset.suffix || '';
                animateCount(el, target, format, suffix);
            });
        };
        if (!('IntersectionObserver' in window)) {
            play();
            return;
        }
        const observer = new IntersectionObserver((entries) => {
            if (entries.some((entry) => entry.isIntersecting)) {
                play();
                observer.disconnect();
            }
        }, { threshold: 0.25 });
        observer.observe(root);
    });
}

function initJourney() {
    document.querySelectorAll('[data-journey]').forEach((root) => {
        const slides = [...root.querySelectorAll('.journey-slide')];
        const buttons = [...root.querySelectorAll('.journey-steps button')];
        if (slides.length < 2) return;
        let index = 0;
        let timer = null;
        const go = (next) => {
            index = (next + slides.length) % slides.length;
            slides.forEach((slide, i) => slide.classList.toggle('is-active', i === index));
            buttons.forEach((button, i) => button.classList.toggle('is-active', i === index));
        };
        const start = () => {
            window.clearInterval(timer);
            timer = window.setInterval(() => go(index + 1), 4000);
        };
        buttons.forEach((button, i) => {
            button.addEventListener('click', () => { go(i); start(); });
        });
        root.addEventListener('mouseenter', () => window.clearInterval(timer));
        root.addEventListener('mouseleave', start);
        start();
    });
}

function initHeroSlider() {
    const track = document.getElementById('hero-track');
    const slides = track ? [...track.children] : [];
    if (slides.length < 2) return;
    let index = 0;
    let timer = null;
    let leavingTimer = null;
    slides[0].classList.add('is-active');
    const go = (next) => {
        const count = slides.length;
        const previous = index;
        index = (next + count) % count;
        if (previous === index) return;
        const outgoing = slides[previous];
        outgoing.classList.remove('is-active');
        outgoing.classList.add('is-leaving');
        slides[index].classList.add('is-active');
        window.clearTimeout(leavingTimer);
        leavingTimer = window.setTimeout(() => outgoing.classList.remove('is-leaving'), 320);
    };
    const start = () => {
        window.clearInterval(timer);
        timer = window.setInterval(() => go(index + 1), 6000);
    };
    const prev = document.getElementById('hero-prev');
    const next = document.getElementById('hero-next');
    if (prev) prev.addEventListener('click', () => { go(index - 1); start(); });
    if (next) next.addEventListener('click', () => { go(index + 1); start(); });
    start();
}

function initSlideBoxes() {
    document.querySelectorAll('[data-slide-box]').forEach((box) => {
        const track = box.querySelector('.slide-track');
        const windowEl = box.querySelector('.slide-window');
        if (!track || !windowEl) return;
        const originals = [...track.children];
        if (originals.length < 2) return;
        originals.forEach((node) => track.appendChild(node.cloneNode(true)));
        let index = 0;
        let step = 0;
        const measure = () => {
            const per = window.innerWidth < 720 ? 1 : (window.innerWidth < 1100 ? 2 : Number(box.dataset.per || 3));
            const gap = 20;
            const card = (windowEl.clientWidth - gap * (per - 1)) / per;
            [...track.children].forEach((child) => {
                child.style.flex = `0 0 ${card}px`;
            });
            step = card + gap;
        };
        const go = (next, animate) => {
            const count = originals.length;
            if (next < 0) next = count - 1;
            track.style.transition = animate === false ? 'none' : 'transform 0.32s ease-out';
            index = next;
            track.style.transform = `translateX(${-index * step}px)`;
            if (index >= count) {
                window.setTimeout(() => {
                    track.style.transition = 'none';
                    index = 0;
                    track.style.transform = 'translateX(0px)';
                }, 340);
            }
        };
        measure();
        go(0, false);
        box.querySelector('.slide-next')?.addEventListener('click', () => go(index + 1));
        box.querySelector('.slide-prev')?.addEventListener('click', () => go(index <= 0 ? originals.length - 1 : index - 1));
        let timer = window.setInterval(() => go(index + 1), 6000);
        box.addEventListener('mouseenter', () => window.clearInterval(timer));
        box.addEventListener('mouseleave', () => {
            timer = window.setInterval(() => go(index + 1), 6000);
        });
        window.addEventListener('resize', () => { measure(); go(index, false); });
        let startX = 0;
        let dragging = false;
        windowEl.addEventListener('pointerdown', (event) => {
            if (event.target.closest('button, a')) return;
            dragging = true;
            startX = event.clientX;
        });
        windowEl.addEventListener('pointerup', (event) => {
            if (!dragging) return;
            dragging = false;
            const delta = event.clientX - startX;
            if (delta < -40) go(index + 1);
            else if (delta > 40) go(index <= 0 ? originals.length - 1 : index - 1);
        });
    });
}

function initQuoteBar() {
    document.querySelectorAll('[data-quote]').forEach((btn) => {
        btn.addEventListener('click', () => {
            openQuote(btn.getAttribute('data-quote'));
        });
    });
}

function initEsgTabs() {
    const tabs = document.querySelectorAll('[data-esg-tab]');
    if (!tabs.length) return;
    tabs.forEach((tab) => {
        tab.addEventListener('click', () => {
            const name = tab.getAttribute('data-esg-tab');
            tabs.forEach((item) => item.classList.toggle('is-active', item === tab));
            document.querySelectorAll('[data-esg-panel]').forEach((panel) => {
                panel.classList.toggle('is-active', panel.getAttribute('data-esg-panel') === name);
            });
        });
    });
}

function applyVehicleFromQuery() {
    const params = new URLSearchParams(window.location.search);
    const vehicle = params.get('vehicle');
    if (!vehicle) return;
    selectFleetVehicle(vehicle);
}

// --- FORM API SUBMISSIONS ---
async function handleFormSubmit(formId, getPayloadFn) {
    const form = document.getElementById(formId);
    if (!form) return;

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        const submitBtn = form.querySelector('button[type="submit"]');
        const originalText = submitBtn.textContent;
        submitBtn.disabled = true;
        submitBtn.textContent = 'Submitting...';

        try {
            const payload = getPayloadFn();
            const response = await fetch('/api/inquiries', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(payload)
            });

            const result = await response.json();

            if (response.ok) {
                alert("Thank you! Your booking request/inquiry has been submitted successfully to SMT. Our supervisors will contact you shortly.");
                form.reset();
                // If outstation, reset return date visibility
                if (formId === 'outstation-form') {
                    toggleReturnDate(true);
                }
            } else {
                alert(`Submission failed: ${result.error || "Please verify fields"}`);
            }
        } catch (err) {
            console.error("API submission error:", err);
            alert("Failed to connect to the SMT server. Please ensure the local backend is running.");
        } finally {
            submitBtn.disabled = false;
            submitBtn.textContent = originalText;
        }
    });
}

// Wire up forms on DOM Content Loaded
document.addEventListener('DOMContentLoaded', () => {
    // 1. Corporate ETS Form Submit
    handleFormSubmit('corporate-ets-form', () => {
        return {
            name: document.getElementById('ets-name').value,
            company: document.getElementById('ets-company').value,
            email: document.getElementById('ets-email').value,
            phone: document.getElementById('ets-phone').value,
            service_type: 'Corporate ETS',
            employee_count: parseInt(document.getElementById('ets-commuters').value) || 0,
            details: document.getElementById('ets-details').value
        };
    });

    // 2. Outstation Form Submit
    handleFormSubmit('outstation-form', () => {
        const tripType = document.querySelector('input[name="outstation_type"]:checked').value;
        const pickup = document.getElementById('out-pickup').value;
        const drop = document.getElementById('out-drop').value;
        const pDate = document.getElementById('out-date').value;
        const rDate = document.getElementById('out-return-date').value;
        const pTime = document.getElementById('out-time').value;
        const passengers = document.getElementById('out-passengers').value;
        const vehicle = document.getElementById('out-vehicle').value;
        const notes = document.getElementById('out-notes').value.trim();

        return {
            name: document.getElementById('out-name').value,
            email: document.getElementById('out-email').value,
            phone: document.getElementById('out-phone').value,
            company: 'Retail client (Outstation)',
            service_type: 'Outstation',
            employee_count: 0,
            details: `Trip Type: ${tripType}
Pickup: ${pickup}
Drop: ${drop}
Pickup Date: ${pDate}
Return Date: ${rDate || 'N/A'}
Time: ${pTime}
Passengers: ${passengers}
Preferred Vehicle: ${vehicle}
Trip Notes: ${notes || 'N/A'}`
        };
    });

    // 3. Airport Form Submit
    handleFormSubmit('airport-form', () => {
        const tripType = document.querySelector('input[name="airport_trip_type"]:checked').value;
        const terminal = document.getElementById('air-terminal').value;
        const cityLoc = document.getElementById('air-location').value;
        const pDate = document.getElementById('air-date').value;
        const pTime = document.getElementById('air-time').value;

        return {
            name: document.getElementById('air-name').value,
            email: document.getElementById('air-email').value,
            phone: document.getElementById('air-phone').value,
            company: 'Retail client (Airport)',
            service_type: 'Airport Transfer',
            employee_count: 0,
            details: `Trip Type: Airport ${tripType}\nTerminal: ${terminal}\nCity Address: ${cityLoc}\nPickup Date: ${pDate}\nTime: ${pTime}`
        };
    });

    // 4. Hourly Rental Form Submit
    handleFormSubmit('rental-form', () => {
        const pickup = document.getElementById('ren-pickup').value;
        const packageSelected = document.getElementById('ren-package').value;
        const pDate = document.getElementById('ren-date').value;
        const pTime = document.getElementById('ren-time').value;

        return {
            name: document.getElementById('ren-name').value,
            email: document.getElementById('ren-email').value,
            phone: document.getElementById('ren-phone').value,
            company: 'Retail client (Rental)',
            service_type: 'Hourly Rental',
            employee_count: 0,
            details: `City: Bangalore\nPickup Address: ${pickup}\nPackage: ${packageSelected}\nPickup Date: ${pDate}\nTime: ${pTime}`
        };
    });

    // Initialize Canvas backgrounds and animations
    initBackgroundNetwork();
    initRoadScene();

    // Mobile Menu Toggle
    const mobileMenuBtn = document.getElementById('mobile-menu-btn');
    const navbarMenu = document.getElementById('navbar-menu');
    if (mobileMenuBtn && navbarMenu) {
        mobileMenuBtn.addEventListener('click', () => {
            navbarMenu.classList.toggle('open');
            mobileMenuBtn.textContent = navbarMenu.classList.contains('open') ? '✕' : '☰';
        });
        
        // Close menu when clicking a link
        navbarMenu.querySelectorAll('a').forEach(link => {
            link.addEventListener('click', () => {
                navbarMenu.classList.remove('open');
                mobileMenuBtn.textContent = '☰';
            });
        });
    }

    initHeroSlider();
    initSlideBoxes();
    initMetrics();
    initJourney();
    initQuoteBar();
    initEsgTabs();
    applyVehicleFromQuery();

    window.addEventListener('scroll', () => {
        const header = document.querySelector('.site-header');
        if (header) header.classList.toggle('is-compact', window.scrollY > 40);
    });

    // Laptop & Mobile View Preview Toggle Logic
    const btnLaptop = document.getElementById('btn-laptop-view');
    const btnMobile = document.getElementById('btn-mobile-view');
    if (btnLaptop && btnMobile) {
        btnLaptop.addEventListener('click', () => {
            document.body.classList.remove('preview-mode-mobile');
            btnLaptop.classList.add('active');
            btnMobile.classList.remove('active');
            window.dispatchEvent(new Event('resize'));
        });
        btnMobile.addEventListener('click', () => {
            document.body.classList.add('preview-mode-mobile');
            btnMobile.classList.add('active');
            btnLaptop.classList.remove('active');
            window.dispatchEvent(new Event('resize'));
        });
    }

    // Initialize Autocomplete for location fields
    initLocationAutocomplete('out-pickup');
    initLocationAutocomplete('out-drop');
    initLocationAutocomplete('air-location');
    initLocationAutocomplete('ren-pickup');
});

// --- HELPDESK FLOATING CHAT WIDGET ---
let chatSessionId = 'smt-session-' + Math.random().toString(36).substring(2, 9);

function toggleChat() {
    const windowEl = document.getElementById('chat-window');
    windowEl.classList.toggle('open');
}

function handleChatKey(event) {
    if (event.key === 'Enter') {
        sendChatMessage();
    }
}

async function sendChatMessage(customMsg = null) {
    const inputEl = document.getElementById('chat-input');
    const msgText = customMsg ? customMsg : inputEl.value.trim();
    
    if (!msgText) return;

    if (!customMsg) {
        inputEl.value = '';
    }

    appendChatBubble(msgText, 'user');

    // Add thinking bubble
    const typingId = appendChatBubble('Thinking...', 'bot typing');

    try {
        const response = await fetch('/api/chat', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                message: msgText,
                session_id: chatSessionId
            })
        });

        const result = await response.json();
        
        const typingEl = document.getElementById(typingId);
        if (typingEl) typingEl.remove();

        if (response.ok) {
            appendChatBubble(result.response, 'bot');
        } else {
            appendChatBubble("Sorry, I had trouble processing that request. Please try again.", 'bot');
        }
    } catch (err) {
        console.error("Chat error:", err);
        const typingEl = document.getElementById(typingId);
        if (typingEl) typingEl.remove();
        appendChatBubble("I'm having trouble connecting to SMT support systems. Please verify the Flask server is running.", 'bot');
    }
}

function sendQuickReply(replyText) {
    sendChatMessage(replyText);
}

function appendChatBubble(text, sender) {
    const chatMsgs = document.getElementById('chat-messages');
    const bubble = document.createElement('div');
    const bubbleId = 'bubble-' + Math.random().toString(36).substring(2, 9);
    
    bubble.id = bubbleId;
    bubble.className = `chat-bubble ${sender}`;
    bubble.innerHTML = text.replace(/\n/g, '<br>');
    
    chatMsgs.appendChild(bubble);
    chatMsgs.scrollTop = chatMsgs.scrollHeight;

    return bubbleId;
}

// --- DYNAMIC BACKGROUND NETWORK CANVAS ---
function initBackgroundNetwork() {
    const canvas = document.getElementById('routing-network-canvas');
    if (!canvas) return;

    const ctx = canvas.getContext('2d');
    let particles = [];
    const maxParticles = 65;
    const connectionDistance = 120;
    let mouse = { x: null, y: null, radius: 150 };

    function resizeCanvas() {
        canvas.width = window.innerWidth;
        canvas.height = window.innerHeight;
    }
    window.addEventListener('resize', resizeCanvas);
    resizeCanvas();

    window.addEventListener('mousemove', (e) => {
        mouse.x = e.clientX;
        mouse.y = e.clientY;
    });

    window.addEventListener('mouseleave', () => {
        mouse.x = null;
        mouse.y = null;
    });

    class Particle {
        constructor() {
            this.x = Math.random() * canvas.width;
            this.y = Math.random() * canvas.height;
            this.vx = (Math.random() - 0.5) * 0.5;
            this.vy = (Math.random() - 0.5) * 0.5;
            this.radius = Math.random() * 2 + 1.2;
            this.color = Math.random() > 0.45 ? 'rgba(30, 27, 75, 0.25)' : 'rgba(245, 158, 11, 0.25)';
        }

        update() {
            if (this.x < 0 || this.x > canvas.width) this.vx = -this.vx;
            if (this.y < 0 || this.y > canvas.height) this.vy = -this.vy;

            this.x += this.vx;
            this.y += this.vy;

            if (mouse.x !== null && mouse.y !== null) {
                const dx = mouse.x - this.x;
                const dy = mouse.y - this.y;
                const dist = Math.sqrt(dx * dx + dy * dy);
                if (dist < mouse.radius) {
                    const force = (mouse.radius - dist) / mouse.radius;
                    this.x += (dx / dist) * force * 0.8;
                    this.y += (dy / dist) * force * 0.8;
                }
            }
        }

        draw() {
            ctx.beginPath();
            ctx.arc(this.x, this.y, this.radius, 0, Math.PI * 2);
            ctx.fillStyle = this.color;
            ctx.fill();
        }
    }

    for (let i = 0; i < maxParticles; i++) {
        particles.push(new Particle());
    }

    function animate() {
        ctx.clearRect(0, 0, canvas.width, canvas.height);

        for (let i = 0; i < particles.length; i++) {
            particles[i].update();
            particles[i].draw();

            for (let j = i + 1; j < particles.length; j++) {
                const dx = particles[i].x - particles[j].x;
                const dy = particles[i].y - particles[j].y;
                const dist = Math.sqrt(dx * dx + dy * dy);

                if (dist < connectionDistance) {
                    const alpha = (1 - dist / connectionDistance) * 0.12;
                    ctx.beginPath();
                    ctx.moveTo(particles[i].x, particles[i].y);
                    ctx.lineTo(particles[j].x, particles[j].y);
                    ctx.strokeStyle = `rgba(30, 27, 75, ${alpha})`;
                    ctx.lineWidth = 0.8;
                    ctx.stroke();
                }
            }
        }

        requestAnimationFrame(animate);
    }

    animate();
}

// --- ROAD SCENE REVEAL ENGINE ---
function initRoadScene() {
    const section = document.getElementById('road-scene');
    if (!section) return;

    // Set scroll handler for header sticky shrink styling
    window.addEventListener('scroll', () => {
        const header = document.querySelector('.jmr-header');
        if (header) {
            if (window.scrollY > 80) {
                header.classList.add('shrink');
            } else {
                header.classList.remove('shrink');
            }
        }
    });
}

// --- LOCATION AUTOCOMPLETE ENGINE ---
function initLocationAutocomplete(inputId) {
    const inputEl = document.getElementById(inputId);
    if (!inputEl) return;

    const parentEl = inputEl.parentElement;
    parentEl.style.position = 'relative';

    let suggestionsContainer = document.createElement('div');
    suggestionsContainer.className = 'autocomplete-suggestions';
    suggestionsContainer.style.display = 'none';
    parentEl.appendChild(suggestionsContainer);

    let debounceTimer;

    inputEl.addEventListener('input', () => {
        clearTimeout(debounceTimer);
        const query = inputEl.value.trim();

        if (query.length < 3) {
            suggestionsContainer.style.display = 'none';
            suggestionsContainer.innerHTML = '';
            return;
        }

        debounceTimer = setTimeout(async () => {
            try {
                const response = await fetch(`/api/places-autocomplete?q=${encodeURIComponent(query)}`);
                if (!response.ok) throw new Error('Network response not ok');
                const data = await response.json();

                if (data.length === 0) {
                    suggestionsContainer.style.display = 'none';
                    suggestionsContainer.innerHTML = '';
                    return;
                }

                suggestionsContainer.innerHTML = '';
                data.forEach(item => {
                    const suggestionEl = document.createElement('div');
                    suggestionEl.className = 'autocomplete-suggestion';
                    suggestionEl.textContent = item.display_name;
                    suggestionEl.addEventListener('click', () => {
                        inputEl.value = item.display_name;
                        suggestionsContainer.style.display = 'none';
                        suggestionsContainer.innerHTML = '';
                        inputEl.dispatchEvent(new Event('input'));
                    });
                    suggestionsContainer.appendChild(suggestionEl);
                });
                suggestionsContainer.style.display = 'block';
            } catch (err) {
                console.error('Failed to load places suggestions:', err);
            }
        }, 300);
    });

    document.addEventListener('click', (e) => {
        if (e.target !== inputEl && e.target !== suggestionsContainer && !suggestionsContainer.contains(e.target)) {
            suggestionsContainer.style.display = 'none';
        }
    });

    inputEl.addEventListener('focus', () => {
        if (suggestionsContainer.children.length > 0) {
            suggestionsContainer.style.display = 'block';
        }
    });
}
