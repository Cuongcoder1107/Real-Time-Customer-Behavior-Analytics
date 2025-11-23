FROM eclipse-temurin:11

ENV SPARK_VERSION=3.5.1
ENV HADOOP_VERSION=3
ENV SPARK_HOME=/opt/spark
ENV PATH=$PATH:$SPARK_HOME/bin:$SPARK_HOME/sbin

RUN apt-get update && apt-get install -y curl python3 python3-pip && apt-get clean

RUN curl -L https://archive.apache.org/dist/spark/spark-$SPARK_VERSION/spark-$SPARK_VERSION-bin-hadoop$HADOOP_VERSION.tgz \
    | tar -xz -C /opt \
    && mv /opt/spark-$SPARK_VERSION-bin-hadoop$HADOOP_VERSION $SPARK_HOME

RUN pip3 install --break-system-packages pymongo redis kafka-python

RUN mkdir -p /opt/spark-app
WORKDIR /opt/spark-app

CMD ["tail", "-f", "/dev/null"]
